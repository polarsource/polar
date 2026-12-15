from collections.abc import Collection, Mapping, Sequence
from uuid import UUID

from sqlalchemy import (
    ARRAY,
    ColumnElement,
    Select,
    Uuid,
    and_,
    any_,
    bindparam,
    case,
    exists,
    func,
    join,
    or_,
    select,
    union_all,
)
from sqlalchemy.orm import load_only, undefer, with_polymorphic

from polar.authz.types import AccessibleOrganizationID
from polar.kit.repository import (
    RepositoryBase,
    RepositoryExternalIDMixin,
    RepositoryIDMixin,
)
from polar.models import (
    Catalog,
    CatalogMeter,
    CustomerSeat,
    Meter,
    MeterReducer,
    ProductPrice,
    ProductPriceMeteredTiers,
    ProductPriceMeteredUnit,
    Reducer,
    Subscription,
    SubscriptionProductPrice,
)
from polar.models.catalog import CatalogStatus
from polar.models.customer_seat import SeatStatus
from polar.models.reducer import ReducerKind
from polar.models.subscription import SubscriptionStatus


class MeterRepository(
    RepositoryExternalIDMixin[Meter],
    RepositoryBase[Meter],
    RepositoryIDMixin[Meter, UUID],
):
    model = Meter

    @staticmethod
    def get_active_clause() -> ColumnElement[bool]:
        """Meters that match events and bill: not archived, not deleted, and not
        a draft's new version, which only goes live when the draft is published."""
        in_draft = (
            select(Catalog.id)
            .where(
                Catalog.id == Meter.catalog_id, Catalog.status == CatalogStatus.draft
            )
            .exists()
        )
        return (
            Meter.archived_at.is_(None)
            & Meter.deleted_at.is_(None)
            & or_(Meter.is_current, ~in_draft)
        )

    def get_active_statement(self) -> Select[Meter]:
        return self.get_base_statement().where(self.get_active_clause())

    async def get_for_ingestion(
        self, organization_ids: Collection[UUID]
    ) -> tuple[Sequence[Meter], Mapping[UUID, Sequence[Reducer]]]:
        result = await self.session.execute(
            _INGESTION_METERS, {"organization_ids": list(organization_ids)}
        )
        meters: dict[UUID, Meter] = {}
        reducers: dict[UUID, dict[UUID, Reducer]] = {id: {} for id in organization_ids}
        for meter, reducer in result:
            meters[meter.id] = meter
            if reducer is not None:
                reducers[meter.organization_id][reducer.id] = reducer
        return list(meters.values()), {
            id: list(by_id.values()) for id, by_id in reducers.items()
        }

    async def get_by_external_id_and_organization(
        self, external_id: str, organization_id: UUID
    ) -> Meter | None:
        statement = self.get_base_statement().where(
            Meter.external_id == external_id,
            Meter.organization_id == organization_id,
            Meter.is_current,
        )
        return await self.get_one_or_none(statement)

    def apply_catalog_filter(
        self,
        statement: Select[Meter],
        org_ids: set[AccessibleOrganizationID],
        catalog_id: Sequence[UUID] | None,
        catalog_status: Sequence[CatalogStatus] | None,
    ) -> Select[Meter]:
        catalog_members = (
            select(CatalogMeter.meter_id)
            .join(CatalogMeter.catalog)
            .where(
                Catalog.organization_id.in_(org_ids),
                CatalogMeter.deleted_at.is_(None),
                Catalog.deleted_at.is_(None),
            )
        )
        if catalog_id is not None:
            statement = statement.where(
                Meter.id.in_(catalog_members.where(Catalog.id.in_(catalog_id)))
            )
        if catalog_status is not None:
            in_status = Meter.id.in_(
                catalog_members.where(Catalog.status.in_(catalog_status))
            )
            statement = statement.where(
                or_(Meter.is_current, in_status)
                if CatalogStatus.live in catalog_status
                else in_status
            )
        return statement

    def get_statement_by_org_ids(
        self, org_ids: set[AccessibleOrganizationID]
    ) -> Select[Meter]:
        return self.get_base_statement().where(Meter.organization_id.in_(org_ids))

    async def get_all_readable_by_ids(
        self, ids: Sequence[UUID], org_ids: set[AccessibleOrganizationID]
    ) -> Sequence[Meter]:
        statement = self.get_statement_by_org_ids(org_ids).where(Meter.id.in_(ids))
        return await self.get_all(statement)

    async def get_readable_by_id(
        self,
        id: UUID,
        org_ids: set[AccessibleOrganizationID],
    ) -> Meter | None:
        statement = self.get_statement_by_org_ids(org_ids).where(Meter.id == id)
        return await self.get_one_or_none(statement)

    async def get_all_by_external_ids(
        self,
        organization_id: UUID,
        external_ids: Sequence[str],
        *,
        for_update: bool = False,
    ) -> Sequence[Meter]:
        statement = (
            self.get_base_statement()
            .where(
                Meter.organization_id == organization_id,
                Meter.external_id.in_(external_ids),
                Meter.deleted_at.is_(None),
                Meter.is_current,
            )
            .options(undefer(Meter.external_id))
        )
        if for_update:
            statement = statement.with_for_update()
        return await self.get_all(statement)

    async def get_external_ids_by_id(self, organization_id: UUID) -> dict[str, str]:
        """Map every meter version's ID to its `external_id`."""
        statement = select(Meter.id, Meter.external_id).where(
            Meter.organization_id == organization_id,
            Meter.external_id.is_not(None),
            Meter.deleted_at.is_(None),
        )
        result = await self.session.execute(statement)
        return {
            str(id): external_id
            for id, external_id in result.tuples()
            if external_id is not None
        }

    async def get_catalog_baseline(self, organization_id: UUID) -> Sequence[Meter]:
        statement = (
            self.get_base_statement()
            .where(
                Meter.organization_id == organization_id,
                Meter.external_id.is_not(None),
                Meter.deleted_at.is_(None),
                Meter.is_current,
            )
            .options(undefer(Meter.external_id))
        )
        return await self.get_all(statement)

    def get_organization_statement(self, organization_id: UUID) -> Select[Meter]:
        return (
            self.get_base_statement()
            .where(
                Meter.organization_id == organization_id,
                Meter.deleted_at.is_(None),
                Meter.is_current,
            )
            .order_by(Meter.created_at, Meter.id)
            .options(undefer(Meter.external_id))
        )

    async def get_billed_by_external_id(
        self, organization_id: UUID, external_id: str, customer_id: UUID
    ) -> Meter | None:
        """The version of the meter the customer's subscription, or the one they
        hold a claimed seat on, bills; or the current version when it bills none."""
        billed_meters = _get_billed_meters_statement([customer_id]).subquery()
        billed = Meter.id.in_(select(billed_meters.c.meter_id))
        statement = (
            self.get_base_statement()
            .where(
                Meter.organization_id == organization_id,
                Meter.external_id == external_id,
                Meter.deleted_at.is_(None),
                or_(Meter.is_current, billed),
            )
            .order_by(case((billed, 0), else_=1), Meter.created_at.desc())
            .limit(1)
        )
        return await self.get_one_or_none(statement)

    async def get_billed_versions(
        self,
        organization_id: UUID,
        customer_ids: Collection[UUID],
        external_ids: Collection[str],
    ) -> dict[UUID, set[UUID]]:
        """The meter version each customer is billed on, for each external ID: the
        newest when they are billed on several."""
        if not customer_ids or not external_ids:
            return {}
        billed_meters = _get_billed_meters_statement(customer_ids).subquery()
        statement = (
            select(billed_meters.c.customer_id, Meter.external_id, Meter.id)
            .join(Meter, Meter.id == billed_meters.c.meter_id)
            .where(
                Meter.organization_id == organization_id,
                Meter.external_id.in_(external_ids),
                Meter.deleted_at.is_(None),
            )
            .order_by(Meter.created_at.desc(), Meter.id.desc())
        )
        newest: dict[tuple[UUID, str | None], UUID] = {}
        for customer_id, external_id, meter_id in await self.session.execute(statement):
            newest.setdefault((customer_id, external_id), meter_id)
        versions: dict[UUID, set[UUID]] = {}
        for (customer_id, _), meter_id in newest.items():
            versions.setdefault(customer_id, set()).add(meter_id)
        return versions

    async def count_billed_customers_by_external_ids(
        self, organization_id: UUID, external_ids: Sequence[str]
    ) -> dict[str, int]:
        """Count the customers with a billable subscription billing any version
        of each external ID."""
        if not external_ids:
            return {}
        price = with_polymorphic(
            ProductPrice, [ProductPriceMeteredUnit, ProductPriceMeteredTiers]
        )
        statement = (
            select(Meter.external_id, func.count(Subscription.customer_id.distinct()))
            .join(
                price,
                price.ProductPriceMeteredUnit.meter_id == Meter.id,
            )
            .join(
                SubscriptionProductPrice,
                SubscriptionProductPrice.product_price_id == price.id,
            )
            .join(
                Subscription,
                Subscription.id == SubscriptionProductPrice.subscription_id,
            )
            .where(
                Meter.organization_id == organization_id,
                Meter.external_id.in_(external_ids),
                price.is_metered,
                Subscription.status.in_(SubscriptionStatus.billable_statuses()),
                ~Subscription.is_deleted,
                ~SubscriptionProductPrice.is_deleted,
            )
            .group_by(Meter.external_id)
        )
        result = await self.session.execute(statement)
        return {
            external_id: count
            for external_id, count in result.tuples()
            if external_id is not None
        }

    async def has_billable_subscriptions(self, meter_id: UUID) -> bool:
        price = with_polymorphic(
            ProductPrice, [ProductPriceMeteredUnit, ProductPriceMeteredTiers]
        )
        statement = select(
            exists()
            .where(
                SubscriptionProductPrice.subscription_id == Subscription.id,
                price.id == SubscriptionProductPrice.product_price_id,
            )
            .where(
                price.is_metered,
                price.ProductPriceMeteredUnit.meter_id == meter_id,
                Subscription.status.in_(SubscriptionStatus.billable_statuses()),
                ~Subscription.is_deleted,
                ~SubscriptionProductPrice.is_deleted,
            )
        )
        result = await self.session.execute(statement)
        return result.scalar_one()


def _get_billed_meters_statement(
    customer_ids: Collection[UUID],
) -> Select[tuple[UUID, UUID]]:
    """The meters each customer is billed on: by their billable subscriptions, and
    by those they hold a claimed seat on."""
    price = with_polymorphic(
        ProductPrice, [ProductPriceMeteredUnit, ProductPriceMeteredTiers]
    )
    billing_subscriptions = union_all(
        select(
            Subscription.customer_id.label("customer_id"),
            Subscription.id.label("subscription_id"),
        ).where(Subscription.customer_id.in_(customer_ids)),
        select(CustomerSeat.customer_id, CustomerSeat.subscription_id).where(
            CustomerSeat.customer_id.in_(customer_ids),
            CustomerSeat.status == SeatStatus.claimed,
        ),
    ).subquery()
    return (
        select(
            billing_subscriptions.c.customer_id,
            price.ProductPriceMeteredUnit.meter_id.label("meter_id"),
        )
        .join(Subscription, Subscription.id == billing_subscriptions.c.subscription_id)
        .join(
            SubscriptionProductPrice,
            SubscriptionProductPrice.subscription_id == Subscription.id,
        )
        .join(price, price.id == SubscriptionProductPrice.product_price_id)
        .where(
            price.is_metered,
            Subscription.status.in_(SubscriptionStatus.billable_statuses()),
            ~Subscription.is_deleted,
            ~SubscriptionProductPrice.is_deleted,
        )
    )


_INGESTION_METERS = (
    select(Meter, Reducer)
    .select_from(Meter)
    .outerjoin(
        join(
            MeterReducer,
            Reducer,
            and_(
                MeterReducer.reducer_id == Reducer.id, Reducer.kind == ReducerKind.usage
            ),
        ),
        and_(
            MeterReducer.meter_id == Meter.id,
            Reducer.organization_id == Meter.organization_id,
        ),
    )
    .where(
        MeterRepository.get_active_clause(),
        Meter.organization_id == any_(bindparam("organization_ids", type_=ARRAY(Uuid))),
    )
    .options(
        load_only(Meter.id, Meter.organization_id, Meter.filter, Meter.aggregation)
    )
)
