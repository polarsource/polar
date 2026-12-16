import builtins
import uuid
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy.orm import selectinload

from polar.auth.models import Agent, AuthSubject, User
from polar.auth.permission import OrganizationPermission
from polar.auth.scope import Scope
from polar.authz.service import (
    assert_organization_permission,
    get_accessible_org_ids,
)
from polar.authz.types import AccessibleOrganizationID
from polar.benefit.grant.repository import BenefitGrantRepository
from polar.benefit.repository import BenefitRepository
from polar.checkout_link.repository import CheckoutLinkRepository
from polar.custom_field.repository import CustomFieldRepository
from polar.exceptions import PolarError, PolarRequestValidationError
from polar.kit.pagination import PaginationParams
from polar.kit.utils import utc_now
from polar.meter.repository import MeterRepository
from polar.meter.service import UniqueAggregationUnsupported
from polar.meter.service import meter as meter_service
from polar.models import (
    Benefit,
    Catalog,
    CustomField,
    Meter,
    Organization,
    Platform,
    Product,
    ProductMedia,
)
from polar.models.catalog import CatalogStatus
from polar.models.organization import resolve_default_customer_email_settings
from polar.models.webhook_endpoint import WebhookEventType
from polar.oauth2.exceptions import InsufficientScopeError
from polar.organization.repository import OrganizationRepository
from polar.postgres import AsyncReadSession, AsyncSession
from polar.product.repository import ProductRepository
from polar.product.service import product as product_service
from polar.webhook.service import webhook as webhook_service

from .members import CatalogMembers, CatalogRemovals
from .members import catalog_members as catalog_members_service
from .repository import (
    CatalogBenefitRepository,
    CatalogMembership,
    CatalogMeterRepository,
    CatalogProductRepository,
    CatalogRepository,
)
from .schemas import (
    CatalogChangeCounts,
    CatalogChanges,
    CatalogUpdate,
    RemovedCatalogItem,
    RemovedCatalogItemResource,
    RemovedCatalogItemStatus,
    RemovedCatalogItemVersion,
)
from .settings import (
    EMAIL_SETTINGS,
    PORTAL_SETTINGS,
    SUBSCRIPTION_SETTINGS,
    current_settings,
)


def _ids(rows: Mapping[str, Benefit | Meter | CustomField]) -> dict[str, uuid.UUID]:
    return {external_id: row.id for external_id, row in rows.items()}


@dataclass
class _RemovedMembership:
    first: int
    last: int
    membership: CatalogMembership


def _removed_memberships(
    catalogs: Sequence[Catalog], memberships: Sequence[CatalogMembership]
) -> dict[str, _RemovedMembership]:
    """Keys listed by a published catalog but not by the live one, the last of
    `catalogs`, with the positions of the first and last catalogs that list them."""
    positions = {catalog.id: position for position, catalog in enumerate(catalogs)}
    live = len(catalogs) - 1
    removed: dict[str, _RemovedMembership] = {}
    for membership in memberships:
        position = positions[membership.catalog_id]
        entry = removed.setdefault(
            membership.external_id, _RemovedMembership(position, position, membership)
        )
        entry.first = min(entry.first, position)
        if position >= entry.last:
            entry.last = position
            entry.membership = membership
    return {key: entry for key, entry in removed.items() if entry.last != live}


def _removed_items(
    resource: RemovedCatalogItemResource,
    catalogs: Sequence[Catalog],
    removed: Mapping[str, _RemovedMembership],
    customers: Mapping[str, int],
) -> list[RemovedCatalogItem]:
    items: list[RemovedCatalogItem] = []
    for external_id, entry in removed.items():
        customers_count = customers.get(external_id, 0)
        items.append(
            RemovedCatalogItem(
                resource=resource,
                external_id=external_id,
                name=entry.membership.name,
                status=RemovedCatalogItemStatus.deprecated
                if customers_count
                else RemovedCatalogItemStatus.removed,
                customers_count=customers_count,
                last_item_id=entry.membership.item_id,
                first_catalog=RemovedCatalogItemVersion.model_validate(
                    catalogs[entry.first]
                ),
                last_catalog=RemovedCatalogItemVersion.model_validate(
                    catalogs[entry.last]
                ),
                removed_in_catalog=RemovedCatalogItemVersion.model_validate(
                    catalogs[entry.last + 1]
                ),
            )
        )
    return items


CatalogKeys = Mapping[tuple[RemovedCatalogItemResource, str], uuid.UUID]


def _change_counts(before: CatalogKeys, after: CatalogKeys) -> CatalogChangeCounts:
    return CatalogChangeCounts(
        added_count=len(after.keys() - before.keys()),
        changed_count=sum(
            before[key] != item_id for key, item_id in after.items() if key in before
        ),
        removed_count=len(before.keys() - after.keys()),
    )


def _catalog_changes(
    catalog: Catalog,
    members: Mapping[uuid.UUID, CatalogKeys],
) -> CatalogChanges:
    """Compare a catalog's keys with its parent's: a key listing another item
    is a new version of it. The first catalog adds every key."""
    before = members.get(catalog.parent_id, {}) if catalog.parent_id else {}
    after = members.get(catalog.id, {})

    def of(resource: RemovedCatalogItemResource) -> CatalogChangeCounts:
        return _change_counts(
            {key: id for key, id in before.items() if key[0] == resource},
            {key: id for key, id in after.items() if key[0] == resource},
        )

    return CatalogChanges(
        **_change_counts(before, after).model_dump(),
        products=of(RemovedCatalogItemResource.product),
        benefits=of(RemovedCatalogItemResource.benefit),
        meters=of(RemovedCatalogItemResource.meter),
    )


class CatalogNotFound(PolarError):
    def __init__(self, id: uuid.UUID) -> None:
        super().__init__(f"No catalog with ID {id}.", 404)


class CatalogNotDraft(PolarError):
    def __init__(self, id: uuid.UUID) -> None:
        super().__init__(f"The catalog {id} isn't a draft.", 409)


class CatalogMissingCurrency(PolarError):
    def __init__(self, currency: str, products: Sequence[Product]) -> None:
        super().__init__(
            f"Every active product must have a price in {currency.upper()}. "
            f"Missing on: {', '.join(product.name for product in products)}.",
            409,
        )


class CatalogUniqueAggregationUnsupported(PolarError):
    def __init__(self, meter: Meter) -> None:
        super().__init__(
            f"The meter {meter.name} uses a unique aggregation, which isn't supported.",
            409,
        )


class CatalogReducerBillingRequired(PolarError):
    def __init__(self) -> None:
        super().__init__(
            "Catalogs need this organization on the new usage billing. "
            "Contact support to switch it.",
            409,
        )


def assert_reducer_billing(organization: Organization) -> None:
    """Moving customers between catalog versions carries their meter credits,
    which only the reducer billing settles correctly."""
    if not organization.is_reducer_billing_enabled:
        raise CatalogReducerBillingRequired()


class CatalogService:
    async def list(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        *,
        organization_id: Sequence[uuid.UUID] | None = None,
        status: Sequence[CatalogStatus] | None = None,
        published_after: datetime | None = None,
        published_before: datetime | None = None,
        pagination: PaginationParams,
    ) -> tuple[Sequence[Catalog], int]:
        org_ids = await self._get_readable_org_ids(session, auth_subject)
        if organization_id is not None:
            org_ids = {oid for oid in org_ids if oid in set(organization_id)}

        repository = CatalogRepository.from_session(session)
        statement = repository.get_statement_by_org_ids(org_ids)
        if status is not None:
            statement = statement.where(Catalog.status.in_(status))
        if published_after is not None:
            statement = statement.where(Catalog.published_at > published_after)
        if published_before is not None:
            statement = statement.where(Catalog.published_at < published_before)
        return await repository.paginate(
            statement,
            limit=pagination.limit,
            page=pagination.page,
        )

    async def get(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        id: uuid.UUID,
    ) -> Catalog | None:
        org_ids = await self._get_readable_org_ids(session, auth_subject)
        repository = CatalogRepository.from_session(session)
        statement = (
            repository.get_statement_by_org_ids(org_ids)
            .where(Catalog.id == id)
            .options(
                selectinload(Catalog.product_members),
                selectinload(Catalog.benefit_members),
                selectinload(Catalog.meter_members),
            )
        )
        return await repository.get_one_or_none(statement)

    async def get_changes(
        self, session: AsyncReadSession, catalogs: Sequence[Catalog]
    ) -> dict[uuid.UUID, CatalogChanges]:
        catalog_ids = builtins.list(
            {catalog.id for catalog in catalogs}
            | {catalog.parent_id for catalog in catalogs if catalog.parent_id}
        )
        members: defaultdict[
            uuid.UUID, dict[tuple[RemovedCatalogItemResource, str], uuid.UUID]
        ] = defaultdict(dict)
        for resource, memberships in (
            (
                RemovedCatalogItemResource.product,
                await CatalogProductRepository.from_session(session).get_memberships(
                    catalog_ids
                ),
            ),
            (
                RemovedCatalogItemResource.benefit,
                await CatalogBenefitRepository.from_session(session).get_memberships(
                    catalog_ids
                ),
            ),
            (
                RemovedCatalogItemResource.meter,
                await CatalogMeterRepository.from_session(session).get_memberships(
                    catalog_ids
                ),
            ),
        ):
            for membership in memberships:
                members[membership.catalog_id][(resource, membership.external_id)] = (
                    membership.item_id
                )
        return {catalog.id: _catalog_changes(catalog, members) for catalog in catalogs}

    async def list_removed(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        organization_id: uuid.UUID,
    ) -> builtins.list[RemovedCatalogItem]:
        if organization_id not in await self._get_readable_org_ids(
            session, auth_subject
        ):
            return []
        catalogs = await CatalogRepository.from_session(session).get_published(
            organization_id
        )
        if not catalogs or catalogs[-1].status != CatalogStatus.live:
            return []
        catalog_ids = [catalog.id for catalog in catalogs]

        products = _removed_memberships(
            catalogs,
            await CatalogProductRepository.from_session(session).get_memberships(
                catalog_ids
            ),
        )
        product_customers = await ProductRepository.from_session(
            session
        ).count_customers_by_external_ids(organization_id, builtins.list(products))
        benefits = _removed_memberships(
            catalogs,
            await CatalogBenefitRepository.from_session(session).get_memberships(
                catalog_ids
            ),
        )
        benefit_customers = await BenefitGrantRepository.from_session(
            session
        ).count_granted_customers_by_benefit_external_ids(
            organization_id, builtins.list(benefits)
        )
        meters = _removed_memberships(
            catalogs,
            await CatalogMeterRepository.from_session(session).get_memberships(
                catalog_ids
            ),
        )
        meter_customers = await MeterRepository.from_session(
            session
        ).count_billed_customers_by_external_ids(organization_id, builtins.list(meters))

        return sorted(
            [
                *_removed_items(
                    RemovedCatalogItemResource.product,
                    catalogs,
                    products,
                    product_customers,
                ),
                *_removed_items(
                    RemovedCatalogItemResource.benefit,
                    catalogs,
                    benefits,
                    benefit_customers,
                ),
                *_removed_items(
                    RemovedCatalogItemResource.meter,
                    catalogs,
                    meters,
                    meter_customers,
                ),
            ],
            key=lambda item: (
                -item.removed_in_catalog.published_at.timestamp(),
                item.external_id,
            ),
        )

    async def get_for_write(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        id: uuid.UUID,
    ) -> Catalog:
        org_ids = await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.products_manage
        )
        catalog = await CatalogRepository.from_session(
            session
        ).get_by_id_with_organization(set(org_ids), id)
        if catalog is None or not catalog.organization.is_catalog_versioning_enabled:
            raise CatalogNotFound(id)
        return catalog

    async def get_draft_for_write(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        id: uuid.UUID,
    ) -> Catalog:
        catalog = await self.get_for_write(session, auth_subject, id)
        if catalog.status != CatalogStatus.draft:
            raise CatalogNotDraft(id)
        return catalog

    async def update(
        self, session: AsyncSession, catalog: Catalog, catalog_update: CatalogUpdate
    ) -> Catalog:
        repository = CatalogRepository.from_session(session)
        # A concurrent publish could turn the draft live after it was loaded.
        await repository.lock(catalog.organization_id)
        await repository.refresh(catalog)
        if catalog.deleted_at is not None:
            raise CatalogNotFound(catalog.id)
        if catalog_update.name is None and catalog.status != CatalogStatus.draft:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "name"),
                        "msg": "A published catalog needs a name.",
                        "input": catalog_update.name,
                    }
                ]
            )
        return await repository.update(
            catalog, update_dict={"name": catalog_update.name}, flush=True
        )

    async def _get_readable_org_ids(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
    ) -> set[AccessibleOrganizationID]:
        org_ids = await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.products_read
        )
        enabled_org_ids = await OrganizationRepository.from_session(
            session
        ).get_ids_with_feature(
            set(org_ids), "config_as_code_enabled", "catalog_versioning_enabled"
        )
        return {oid for oid in org_ids if oid in enabled_org_ids}

    async def resolve(
        self,
        session: AsyncReadSession,
        organization: Organization,
        id: uuid.UUID | None,
    ) -> Catalog | None:
        """Return the catalog with this ID, or the live catalog when `id` is None.

        The live catalog is None before the first publish.
        """
        repository = CatalogRepository.from_session(session)
        if id is None:
            return await repository.get_live(organization.id)
        catalog = await repository.get_by_organization_and_id(organization.id, id)
        if catalog is None:
            raise CatalogNotFound(id)
        return catalog

    def get_settings(
        self, organization: Organization, catalog: Catalog | None
    ) -> dict[str, Any]:
        """Settings of a catalog, by `Organization` attribute name: a draft's
        changes or an archived catalog's snapshot over the organization's."""
        settings = current_settings(organization)
        if (
            catalog is not None
            and catalog.status != CatalogStatus.live
            and catalog.settings is not None
        ):
            settings.update(catalog.settings)
        return settings

    async def update_settings(
        self,
        session: AsyncSession,
        organization: Organization,
        settings: Mapping[str, Any],
    ) -> None:
        """Set these settings, by `Organization` attribute name, on the
        organization."""
        update_dict: dict[str, Any] = {}
        subscription: dict[str, Any] = dict(organization.subscription_settings)
        portal: dict[str, Any] = dict(organization.customer_portal_settings)
        emails: dict[str, Any] = dict(
            resolve_default_customer_email_settings(
                organization.customer_email_settings
            )
        )
        for name, value in settings.items():
            if name in SUBSCRIPTION_SETTINGS:
                subscription[name] = value
                update_dict["subscription_settings"] = subscription
            elif name in PORTAL_SETTINGS:
                group, key = PORTAL_SETTINGS[name]
                portal[group] = {**portal.get(group, {}), key: value}
                update_dict["customer_portal_settings"] = portal
            elif name in EMAIL_SETTINGS:
                emails[EMAIL_SETTINGS[name]] = value
                update_dict["customer_email_settings"] = emails
            else:
                update_dict[name] = value
        await OrganizationRepository.from_session(session).update(
            organization, update_dict=update_dict
        )

    async def publish(
        self,
        session: AsyncSession,
        organization: Organization,
        live: Catalog | None,
        new: CatalogMembers,
        version_hash: str,
        removed: CatalogRemovals,
        name: str | None = None,
    ) -> Catalog:
        repository = CatalogRepository.from_session(session)
        await repository.lock(organization.id)
        members = await catalog_members_service.next_members(
            session, organization, live, new, removed
        )
        await self._replace_live(session, organization, live, members)
        catalog = await repository.create(
            Catalog(
                organization=organization,
                name=name
                if name is not None
                else await catalog_members_service.get_default_name(
                    session, organization
                ),
                version_hash=version_hash,
                parent=live,
                status=CatalogStatus.live,
                published_at=utc_now(),
                settings=current_settings(organization),
            ),
            flush=True,
        )
        await catalog_members_service.add_members(session, catalog, members)
        return catalog

    async def publish_draft(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        organization: Organization,
        draft: Catalog,
        *,
        name: str | None = None,
    ) -> Catalog:
        """Make the draft live, named `name` when given: its new rows become
        current, the live rows it replaces or leaves out stop being current,
        and checkout links follow the new product rows. Its new meters start matching events, and the
        organization takes the settings it changes.

        Publishing needs the `catalogs:write` scope, so a token that can edit
        products can't change live pricing unless it was granted that too, and
        the `catalog:publish` permission (owners and admins).
        A draft that changes benefits, meters or custom fields also needs
        `benefits:write`, `meters:write` or `custom_fields:write`, and one that
        changes settings needs `organizations:write` and permission to manage
        the organization, as applying them does."""
        if Scope.catalogs_write not in auth_subject.scopes:
            raise InsufficientScopeError({str(Scope.catalogs_write)})
        await assert_organization_permission(
            session,
            auth_subject,
            organization.id,
            OrganizationPermission.catalog_publish,
        )
        assert_reducer_billing(organization)
        repository = CatalogRepository.from_session(session)
        await repository.lock(organization.id)
        await self._assert_still_draft(session, draft)
        live = await repository.get_live(organization.id)

        members = await catalog_members_service.get_members(
            session, organization, draft
        )
        live_members = await catalog_members_service.get_members(
            session, organization, live
        )
        rows: Mapping[str, Benefit | Meter | CustomField]
        live_rows: Mapping[str, Benefit | Meter | CustomField]
        for scope, rows, live_rows in (
            (Scope.benefits_write, members.benefits, live_members.benefits),
            (Scope.meters_write, members.meters, live_members.meters),
            (
                Scope.custom_fields_write,
                members.custom_fields,
                live_members.custom_fields,
            ),
        ):
            if _ids(rows) != _ids(live_rows) and scope not in auth_subject.scopes:
                raise InsufficientScopeError({str(scope)})
        current = current_settings(organization)
        settings = {
            name: value
            for name, value in (draft.settings or {}).items()
            if current[name] != value
        }
        if settings:
            if Scope.organizations_write not in auth_subject.scopes:
                raise InsufficientScopeError({str(Scope.organizations_write)})
            await assert_organization_permission(
                session,
                auth_subject,
                organization.id,
                OrganizationPermission.organization_manage,
            )
        await self._replace_live(session, organization, live, members)
        product_repository = ProductRepository.from_session(session)
        for product in members.products.values():
            if product.catalog_id == draft.id:
                await product_repository.update(
                    product, update_dict={"is_current": True}, flush=True
                )
        benefit_repository = BenefitRepository.from_session(session)
        for benefit in members.benefits.values():
            if benefit.catalog_id == draft.id:
                await benefit_repository.update(
                    benefit, update_dict={"is_current": True}, flush=True
                )
        meter_repository = MeterRepository.from_session(session)
        for meter in members.meters.values():
            if meter.catalog_id == draft.id:
                await meter_repository.update(
                    meter, update_dict={"is_current": True}, flush=True
                )
                try:
                    await meter_service.activate(session, meter)
                except UniqueAggregationUnsupported as e:
                    raise CatalogUniqueAggregationUnsupported(meter) from e
        custom_field_repository = CustomFieldRepository.from_session(session)
        for custom_field in members.custom_fields.values():
            if custom_field.catalog_id == draft.id:
                await custom_field_repository.update(
                    custom_field, update_dict={"is_current": True}, flush=True
                )
        if settings:
            await self.update_settings(session, organization, settings)
            await webhook_service.send(
                session,
                organization,
                WebhookEventType.organization_updated,
                organization,
            )
        missing_currency = await product_repository.get_products_without_currency(
            organization.id, organization.default_presentment_currency
        )
        if missing_currency:
            raise CatalogMissingCurrency(
                organization.default_presentment_currency, missing_currency
            )
        return await repository.update(
            draft,
            update_dict={
                "status": CatalogStatus.live,
                "published_at": utc_now(),
                "settings": current_settings(organization),
                "name": name
                or draft.name
                or await catalog_members_service.get_default_name(
                    session, organization
                ),
            },
            flush=True,
        )

    async def _replace_live(
        self,
        session: AsyncSession,
        organization: Organization,
        live: Catalog | None,
        members: CatalogMembers,
    ) -> None:
        replaced = await self._retire(session, organization, live, members)
        await self._repoint_checkout_links(session, replaced)
        if live is not None:
            await CatalogRepository.from_session(session).update(
                live, update_dict={"status": CatalogStatus.archived}, flush=True
            )

    async def _retire(
        self,
        session: AsyncSession,
        organization: Organization,
        live: Catalog | None,
        members: CatalogMembers,
    ) -> Sequence[tuple[Product, Product]]:
        """Stop selling the live rows the next catalog replaces or leaves out.
        Return the replaced products with their replacement, and take the
        products it leaves out off checkout links, as archiving does.

        Send `product.updated` and `benefit.updated` for the rows this retires.
        Apply already retired, and announced, the rows it replaced."""
        if live is None:
            return ()
        replaced: builtins.list[tuple[Product, Product]] = []
        product_repository = ProductRepository.from_session(session)
        for member in await CatalogProductRepository.from_session(
            session
        ).get_all_by_catalog(live.id):
            product = members.products.get(member.external_id)
            if product is not None and product.id == member.product_id:
                continue
            was_current = member.product.is_current
            await product_repository.update(
                member.product, update_dict={"is_current": False}, flush=True
            )
            if was_current:
                await product_service.notify_retired(session, member.product)
            if product is not None:
                replaced.append((member.product, product))
            else:
                await CheckoutLinkRepository.from_session(session).archive_product(
                    member.product_id
                )
        benefit_repository = BenefitRepository.from_session(session)
        for external_id, benefit in (
            await catalog_members_service.get_catalog_benefits(
                session, organization, live
            )
        ).items():
            next_benefit = members.benefits.get(external_id)
            if next_benefit is not None and next_benefit.id == benefit.id:
                continue
            was_current = benefit.is_current
            await benefit_repository.update(
                benefit, update_dict={"is_current": False}, flush=True
            )
            if was_current:
                await webhook_service.send(
                    session, organization, WebhookEventType.benefit_updated, benefit
                )
        meter_repository = MeterRepository.from_session(session)
        for external_id, meter in (
            await catalog_members_service.get_catalog_meters(
                session, organization, live
            )
        ).items():
            next_meter = members.meters.get(external_id)
            if next_meter is not None and next_meter.id == meter.id:
                continue
            await meter_repository.update(
                meter, update_dict={"is_current": False}, flush=True
            )
        custom_field_repository = CustomFieldRepository.from_session(session)
        for slug, custom_field in (
            await catalog_members_service.get_catalog_custom_fields(
                session, organization, live
            )
        ).items():
            next_custom_field = members.custom_fields.get(slug)
            if (
                next_custom_field is not None
                and next_custom_field.id == custom_field.id
            ):
                continue
            await custom_field_repository.update(
                custom_field, update_dict={"is_current": False}, flush=True
            )
        return replaced

    async def _repoint_checkout_links(
        self, session: AsyncSession, replaced: Sequence[tuple[Product, Product]]
    ) -> None:
        """Point checkout links at the new version. Discounts restricted to a
        product already cover all its versions."""
        checkout_link_repository = CheckoutLinkRepository.from_session(session)
        for previous, product in replaced:
            await checkout_link_repository.replace_product(previous.id, product.id)

    async def _assert_still_draft(self, session: AsyncSession, draft: Catalog) -> None:
        """Re-read the draft under the catalog lock: a concurrent publish or
        discard may have committed since it was loaded."""
        await CatalogRepository.from_session(session).refresh(draft)
        if draft.status != CatalogStatus.draft or draft.deleted_at is not None:
            raise CatalogNotDraft(draft.id)

    def copy_product_settings(self, product: Product, new_product: Product) -> None:
        """Copy what config doesn't describe onto a product's new version."""
        new_product.is_tax_applicable = product.is_tax_applicable
        new_product.tax_code = product.tax_code
        new_product.product_medias = [
            ProductMedia(file=media.file, order=media.order)
            for media in product.product_medias
        ]


catalog = CatalogService()
