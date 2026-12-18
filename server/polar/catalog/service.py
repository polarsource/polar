import builtins
import hashlib
import json
import uuid
from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, cast

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload, undefer
from sqlalchemy.orm.attributes import set_committed_value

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
from polar.benefit.strategies.meter_credit.properties import (
    BenefitMeterCreditProperties,
)
from polar.custom_field.repository import CustomFieldRepository
from polar.exceptions import NotPermitted, PolarError, PolarRequestValidationError
from polar.kit.db.models import RecordModel
from polar.kit.pagination import PaginationParams
from polar.kit.utils import utc_now
from polar.meter.repository import MeterRepository
from polar.models import (
    Benefit,
    Catalog,
    CatalogBenefit,
    CatalogCustomField,
    CatalogMeter,
    CatalogProduct,
    CustomField,
    Meter,
    Organization,
    Platform,
    Product,
    ProductMedia,
)
from polar.models.benefit import BenefitType
from polar.models.catalog import CatalogStatus
from polar.models.organization import resolve_default_customer_email_settings
from polar.models.product_price import MeteredPrice
from polar.models.webhook_endpoint import WebhookEventType
from polar.oauth2.exceptions import InsufficientScopeError
from polar.organization.repository import OrganizationRepository
from polar.organization.resolver import get_payload_organization
from polar.postgres import AsyncReadSession, AsyncSession
from polar.product.repository import ProductRepository
from polar.webhook.service import webhook as webhook_service

from . import external_ids
from .copy import copy_member, copy_product
from .repository import (
    CatalogBenefitRepository,
    CatalogCustomFieldRepository,
    CatalogMembership,
    CatalogMeterRepository,
    CatalogProductRepository,
    CatalogRepository,
)
from .schemas import (
    CatalogChangeCounts,
    CatalogChanges,
    CatalogEnable,
    CatalogExternalIDAssignment,
    CatalogResource,
    CatalogUpdate,
    RemovedCatalogItem,
    RemovedCatalogItemStatus,
    RemovedCatalogItemVersion,
)


@dataclass
class CatalogEntries:
    """A catalog's contents by `external_id`, and custom fields by `slug`.
    Each resource has its own namespace."""

    products: dict[str, str] = field(default_factory=dict)
    benefits: dict[str, str] = field(default_factory=dict)
    meters: dict[str, str] = field(default_factory=dict)
    custom_fields: dict[str, str] = field(default_factory=dict)

    def __bool__(self) -> bool:
        return bool(self.products or self.benefits or self.meters or self.custom_fields)

    def updated(
        self, definitions: "CatalogEntries", removed: "CatalogRemovals"
    ) -> "CatalogEntries":
        return CatalogEntries(
            products={
                **{k: v for k, v in self.products.items() if k not in removed.products},
                **definitions.products,
            },
            benefits={
                **{k: v for k, v in self.benefits.items() if k not in removed.benefits},
                **definitions.benefits,
            },
            meters={
                **{k: v for k, v in self.meters.items() if k not in removed.meters},
                **definitions.meters,
            },
            custom_fields={
                **{
                    k: v
                    for k, v in self.custom_fields.items()
                    if k not in removed.custom_fields
                },
                **definitions.custom_fields,
            },
        )


@dataclass(frozen=True)
class CatalogRemovals:
    """The keys leaving the catalog."""

    products: Collection[str] = ()
    benefits: Collection[str] = ()
    meters: Collection[str] = ()
    custom_fields: Collection[str] = ()

    def __bool__(self) -> bool:
        return bool(self.products or self.benefits or self.meters or self.custom_fields)


def compute_version_hash(
    parent_hash: str | None,
    entries: Mapping[str, str],
    benefits: Mapping[str, str] | None = None,
    meters: Mapping[str, str] | None = None,
    custom_fields: Mapping[str, str] | None = None,
) -> str:
    """Hash a catalog like a git commit: its parent's version hash, plus what it contains."""
    lines = [
        parent_hash or "",
        *(f"{key}={value}" for key, value in sorted(entries.items())),
    ]
    if benefits:
        lines.append(json.dumps({"benefits": benefits}, sort_keys=True))
    if meters:
        lines.append(json.dumps({"meters": meters}, sort_keys=True))
    if custom_fields:
        lines.append(json.dumps({"custom_fields": custom_fields}, sort_keys=True))
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


def hash_entries(parent_hash: str | None, entries: CatalogEntries) -> str:
    return compute_version_hash(
        parent_hash,
        entries.products,
        entries.benefits,
        entries.meters,
        entries.custom_fields,
    )


PAYMENT_SETTINGS = ("default_presentment_currency", "default_tax_behavior")
SUBSCRIPTION_SETTINGS = (
    "allow_multiple_subscriptions",
    "proration_behavior",
    "benefit_revocation_grace_period",
    "trial_ended_reactivation_period",
    "prevent_trial_abuse",
)
PORTAL_SETTINGS = {
    "customer_portal_usage_show": ("usage", "show"),
    "customer_portal_subscription_update_plan": ("subscription", "update_plan"),
    "customer_portal_subscription_update_seats": ("subscription", "update_seats"),
    "customer_portal_subscription_update_units": ("subscription", "update_units"),
    "customer_portal_subscription_pause": ("subscription", "pause"),
    "customer_portal_customer_allow_email_change": ("customer", "allow_email_change"),
}
EMAIL_SETTINGS = {
    "customer_email_order_confirmation": "order_confirmation",
    "customer_email_subscription_confirmation": "subscription_confirmation",
    "customer_email_subscription_trial_conversion_reminder": "subscription_trial_conversion_reminder",
    "customer_email_subscription_cycled_after_trial": "subscription_cycled_after_trial",
    "customer_email_subscription_renewal_reminder": "subscription_renewal_reminder",
    "customer_email_subscription_cycled": "subscription_cycled",
    "customer_email_payment_method_expiration_reminder": "payment_method_expiration_reminder",
    "customer_email_subscription_past_due": "subscription_past_due",
    "customer_email_subscription_updated": "subscription_updated",
    "customer_email_subscription_paused": "subscription_paused",
    "customer_email_subscription_resumed": "subscription_resumed",
    "customer_email_subscription_cancellation": "subscription_cancellation",
    "customer_email_subscription_uncanceled": "subscription_uncanceled",
    "customer_email_subscription_revoked": "subscription_revoked",
}
CATALOG_SETTINGS = (
    *PAYMENT_SETTINGS,
    *SUBSCRIPTION_SETTINGS,
    *PORTAL_SETTINGS,
    *EMAIL_SETTINGS,
)


def current_settings(organization: Organization) -> dict[str, Any]:
    emails: Mapping[str, Any] = resolve_default_customer_email_settings(
        organization.customer_email_settings
    )
    return {
        name: emails[EMAIL_SETTINGS[name]]
        if name in EMAIL_SETTINGS
        else getattr(organization, name)
        for name in CATALOG_SETTINGS
    }


@dataclass
class CatalogMembers:
    products: dict[str, Product] = field(default_factory=dict)
    benefits: dict[str, Benefit] = field(default_factory=dict)
    meters: dict[str, Meter] = field(default_factory=dict)
    custom_fields: dict[str, CustomField] = field(default_factory=dict)


_ASSIGNMENT_SCOPES = {
    CatalogResource.meter: Scope.meters_write,
    CatalogResource.benefit: Scope.benefits_write,
    CatalogResource.product: Scope.products_write,
}


def _field(model: type[RecordModel]) -> str:
    """The `CatalogMembers` and `CatalogRemovals` field that holds this model."""
    if issubclass(model, Product):
        return "products"
    if issubclass(model, Benefit):
        return "benefits"
    if issubclass(model, Meter):
        return "meters"
    return "custom_fields"


def _key(member: Product | Benefit | Meter | CustomField) -> str | None:
    """What identifies a member across its versions."""
    return member.slug if isinstance(member, CustomField) else member.external_id


def _entries(members: CatalogMembers) -> CatalogEntries:
    return CatalogEntries(
        products={key: str(member.id) for key, member in members.products.items()},
        benefits={key: str(member.id) for key, member in members.benefits.items()},
        meters={key: str(member.id) for key, member in members.meters.items()},
        custom_fields={
            key: str(member.id) for key, member in members.custom_fields.items()
        },
    )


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
    resource: CatalogResource,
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


CatalogKeys = Mapping[tuple[CatalogResource, str], uuid.UUID]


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

    def of(resource: CatalogResource) -> CatalogChangeCounts:
        return _change_counts(
            {key: id for key, id in before.items() if key[0] == resource},
            {key: id for key, id in after.items() if key[0] == resource},
        )

    return CatalogChanges(
        **_change_counts(before, after).model_dump(),
        products=of(CatalogResource.product),
        benefits=of(CatalogResource.benefit),
        meters=of(CatalogResource.meter),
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


class CatalogExternalIDRequired(PolarError):
    def __init__(self, kind: str) -> None:
        super().__init__(
            f"This organization versions its catalog, and this {kind} has no "
            "external ID, so it can't be changed.",
            409,
        )


class CatalogArchiveNotSupported(PolarError):
    def __init__(self) -> None:
        super().__init__(
            "This organization versions its catalog, so products aren't "
            "archived. Delete the product to remove it from the next version.",
            409,
        )


class CatalogMeterInUse(PolarError):
    def __init__(self) -> None:
        super().__init__(
            "A product or benefit still uses this meter, so it can't leave the "
            "catalog. Change or delete them first.",
            409,
        )


class CatalogExternalIDConflict(PolarError):
    def __init__(self) -> None:
        super().__init__(
            "Another request gave a resource the same external ID. Try again.", 409
        )


class CatalogVersionNotEditable(PolarError):
    def __init__(self, kind: str) -> None:
        super().__init__(
            f"This is an earlier version of the {kind}. Change its current "
            "version instead.",
            409,
        )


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
            uuid.UUID, dict[tuple[CatalogResource, str], uuid.UUID]
        ] = defaultdict(dict)
        for resource, memberships in (
            (
                CatalogResource.product,
                await CatalogProductRepository.from_session(session).get_memberships(
                    catalog_ids
                ),
            ),
            (
                CatalogResource.benefit,
                await CatalogBenefitRepository.from_session(session).get_memberships(
                    catalog_ids
                ),
            ),
            (
                CatalogResource.meter,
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
                    CatalogResource.product,
                    catalogs,
                    products,
                    product_customers,
                ),
                *_removed_items(
                    CatalogResource.benefit,
                    catalogs,
                    benefits,
                    benefit_customers,
                ),
                *_removed_items(
                    CatalogResource.meter,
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

    async def lists_benefits(self, session: AsyncReadSession, catalog: Catalog) -> bool:
        """Whether the catalog records its benefits. Catalogs published before
        the organization's first one that does were published before benefits
        were versioned. Drafts always do."""
        if catalog.status == CatalogStatus.draft:
            return True
        first = await CatalogBenefitRepository.from_session(
            session
        ).get_first_published_at(catalog.organization_id)
        return first is not None and (
            catalog.published_at is None or catalog.published_at >= first
        )

    async def get_catalog_benefits(
        self,
        session: AsyncReadSession,
        organization: Organization,
        catalog: Catalog | None,
    ) -> dict[str, Benefit]:
        """Benefits of a catalog, by `external_id`.

        A catalog published before benefits were versioned has the current
        benefits, as does no catalog before the first publish.
        """
        if catalog is not None and await self.lists_benefits(session, catalog):
            return {
                member.external_id: member.benefit
                for member in await CatalogBenefitRepository.from_session(
                    session
                ).get_all_by_catalog(catalog.id)
            }
        return {
            benefit.external_id: benefit
            for benefit in await BenefitRepository.from_session(
                session
            ).get_catalog_baseline(organization.id)
            if benefit.external_id is not None
        }

    async def lists_meters(self, session: AsyncReadSession, catalog: Catalog) -> bool:
        """Whether the catalog records its meters, as `lists_benefits` does for
        benefits. A draft without meters that was saved before the first catalog
        listing meters was published predates meter versioning, and keeps the
        live meters."""
        repository = CatalogMeterRepository.from_session(session)
        first = await repository.get_first_published_at(catalog.organization_id)
        if catalog.status == CatalogStatus.draft:
            saved_at = catalog.modified_at or catalog.created_at
            return (
                first is not None and first <= saved_at
            ) or await repository.has_members(catalog.id)
        return first is not None and (
            catalog.published_at is None or catalog.published_at >= first
        )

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

    async def get_catalog_meters(
        self,
        session: AsyncReadSession,
        organization: Organization,
        catalog: Catalog | None,
    ) -> dict[str, Meter]:
        """Meters of a catalog, by `external_id`.

        A catalog published before meters were versioned has the current
        meters, as does no catalog before the first publish.
        """
        if catalog is not None and await self.lists_meters(session, catalog):
            return {
                member.external_id: member.meter
                for member in await CatalogMeterRepository.from_session(
                    session
                ).get_all_by_catalog(catalog.id)
            }
        return {
            meter.external_id: meter
            for meter in await MeterRepository.from_session(
                session
            ).get_catalog_baseline(organization.id)
            if meter.external_id is not None
        }

    async def lists_custom_fields(
        self, session: AsyncReadSession, catalog: Catalog
    ) -> bool:
        """Whether the catalog records its custom fields, as `lists_benefits` does
        for benefits. A draft without custom fields that was saved before the
        first catalog listing custom fields was published predates custom field
        versioning, and keeps the current custom fields."""
        repository = CatalogCustomFieldRepository.from_session(session)
        first = await repository.get_first_published_at(catalog.organization_id)
        if catalog.status == CatalogStatus.draft:
            saved_at = catalog.modified_at or catalog.created_at
            return (
                first is not None and first <= saved_at
            ) or await repository.has_members(catalog.id)
        return first is not None and (
            catalog.published_at is None or catalog.published_at >= first
        )

    async def get_catalog_custom_fields(
        self,
        session: AsyncReadSession,
        organization: Organization,
        catalog: Catalog | None,
    ) -> dict[str, CustomField]:
        """Custom fields of a catalog, by `slug`.

        A catalog published before custom fields were versioned has the current
        custom fields, as does no catalog before the first publish.
        """
        if catalog is not None and await self.lists_custom_fields(session, catalog):
            return {
                member.slug: member.custom_field
                for member in await CatalogCustomFieldRepository.from_session(
                    session
                ).get_all_by_catalog(catalog.id)
            }
        repository = CustomFieldRepository.from_session(session)
        return {
            custom_field.slug: custom_field
            for custom_field in await repository.get_all(
                repository.get_current_statement(organization.id)
            )
        }

    async def get_live_entries(
        self,
        session: AsyncReadSession,
        organization: Organization,
        live: Catalog | None,
    ) -> tuple[str | None, CatalogEntries]:
        """Return the live catalog's version hash and contents.

        Before the first publish, that's the catalog apply creates from the
        existing products and benefits.
        """
        if live is not None:
            members = await CatalogProductRepository.from_session(
                session
            ).get_all_by_catalog(live.id)
            products = {
                member.external_id: str(member.product_id) for member in members
            }
        else:
            products = {
                product.external_id: str(product.id)
                for product in await ProductRepository.from_session(
                    session
                ).get_catalog_baseline(organization.id)
                if product.external_id is not None
            }
        entries = CatalogEntries(
            products=products,
            benefits={
                external_id: str(benefit.id)
                for external_id, benefit in (
                    await self.get_catalog_benefits(session, organization, live)
                ).items()
            },
            meters={
                external_id: str(meter.id)
                for external_id, meter in (
                    await self.get_catalog_meters(session, organization, live)
                ).items()
            },
            custom_fields={
                slug: str(custom_field.id)
                for slug, custom_field in (
                    await self.get_catalog_custom_fields(session, organization, live)
                ).items()
            },
        )
        if live is not None:
            return live.version_hash, entries
        if not entries:
            return None, entries
        return hash_entries(None, entries), entries

    async def get_next_version_hash(
        self,
        session: AsyncReadSession,
        organization: Organization,
        live: Catalog | None,
        definitions: CatalogEntries,
        removed: CatalogRemovals,
        settings: Mapping[str, Any],
    ) -> tuple[str | None, str | None]:
        """Return the live version hash, and the version hash of the catalog these
        new definitions, without the removed entries and with these settings
        changes, would publish."""
        before, entries = await self.get_live_entries(session, organization, live)
        if not definitions and not removed and not settings:
            return before, before
        return before, hash_entries(before, entries.updated(definitions, removed))

    async def get_default_name(
        self,
        session: AsyncReadSession,
        organization: Organization,
        *,
        after_baseline: bool = False,
    ) -> str:
        """Name the next catalog `v{n}`, n being its position in the organization's
        history. Soft-deleted catalogs still count, so n never goes backwards.

        `get_or_create_live` and `publish` take `CatalogRepository.lock` before
        naming a catalog, so concurrent publishes can't get the same n.
        """
        count = await CatalogRepository.from_session(session).count_by_organization(
            organization.id
        )
        return f"v{count + (2 if after_baseline else 1)}"

    async def enable(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        catalog_enable: CatalogEnable,
    ) -> None:
        """Make the catalog as it is now the organization's first version.

        Polar staff turn versioning on for now, so it has to be on already."""
        organization = await get_payload_organization(
            session, auth_subject, catalog_enable
        )
        await assert_organization_permission(
            session,
            auth_subject,
            organization.id,
            OrganizationPermission.organization_manage,
        )
        if not organization.is_catalog_versioning_enabled:
            raise NotPermitted(
                "Catalog versioning isn't enabled for this organization."
            )
        try:
            await self.adopt(
                session, auth_subject, organization, catalog_enable.external_ids
            )
        except IntegrityError as e:
            raise CatalogExternalIDConflict() from e

    async def adopt(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        organization: Organization,
        assignments: Sequence[CatalogExternalIDAssignment],
    ) -> None:
        """Make the organization's catalog as it is now its first version:
        existing meters, benefits and products get the requested external IDs,
        archived products stop being current, and what has an external ID is
        published as the live catalog, unless one is already live.

        Assigning needs the write scope of each resource type it touches and
        permission to manage products. It doesn't turn versioning on: the
        caller sets its own flag."""
        if assignments:
            for resource in {assignment.resource for assignment in assignments}:
                scope = _ASSIGNMENT_SCOPES[resource]
                if scope not in auth_subject.scopes:
                    raise InsufficientScopeError({str(scope)})
            await assert_organization_permission(
                session,
                auth_subject,
                organization.id,
                OrganizationPermission.products_manage,
            )
            await external_ids.assign(session, organization, assignments)
        product_repository = ProductRepository.from_session(session)
        for product in await product_repository.get_all(
            product_repository.get_organization_statement(organization.id).where(
                Product.is_archived.is_(True)
            )
        ):
            await product_repository.update(
                product, update_dict={"is_current": False}, flush=True
            )
        await self.get_or_create_live(session, organization)

    async def get_or_create_live(
        self, session: AsyncSession, organization: Organization
    ) -> Catalog | None:
        repository = CatalogRepository.from_session(session)
        await repository.lock(organization.id)
        live = await repository.get_live(organization.id)
        if live is not None:
            return live

        version_hash, _ = await self.get_live_entries(session, organization, None)
        if version_hash is None:
            return None
        products = await ProductRepository.from_session(session).get_catalog_baseline(
            organization.id
        )
        benefits = await self.get_catalog_benefits(session, organization, None)
        meters = await self.get_catalog_meters(session, organization, None)
        custom_fields = await self.get_catalog_custom_fields(
            session, organization, None
        )

        catalog = await repository.create(
            Catalog(
                organization=organization,
                name=await self.get_default_name(session, organization),
                version_hash=version_hash,
                status=CatalogStatus.live,
                published_at=utc_now(),
                settings=current_settings(organization),
            ),
            flush=True,
        )
        await self._add_members(
            session,
            catalog,
            CatalogMembers(
                products={
                    product.external_id: product
                    for product in products
                    if product.external_id is not None
                },
                benefits=benefits,
                meters=meters,
                custom_fields=custom_fields,
            ),
        )
        return catalog

    async def _next_members(
        self,
        session: AsyncReadSession,
        organization: Organization,
        live: Catalog | None,
        new: CatalogMembers,
        removed: CatalogRemovals,
    ) -> CatalogMembers:
        members = await self.get_members(session, organization, live)
        for external_id in removed.products:
            members.products.pop(external_id)
        for external_id in removed.benefits:
            members.benefits.pop(external_id)
        for external_id in removed.meters:
            members.meters.pop(external_id)
        for slug in removed.custom_fields:
            members.custom_fields.pop(slug)
        return CatalogMembers(
            products={**members.products, **new.products},
            benefits={**members.benefits, **new.benefits},
            meters={**members.meters, **new.meters},
            custom_fields={**members.custom_fields, **new.custom_fields},
        )

    async def get_members(
        self,
        session: AsyncReadSession,
        organization: Organization,
        catalog: Catalog | None,
    ) -> CatalogMembers:
        return CatalogMembers(
            products={}
            if catalog is None
            else {
                member.external_id: member.product
                for member in await CatalogProductRepository.from_session(
                    session
                ).get_all_by_catalog(catalog.id)
            },
            benefits=await self.get_catalog_benefits(session, organization, catalog),
            meters=await self.get_catalog_meters(session, organization, catalog),
            custom_fields=await self.get_catalog_custom_fields(
                session, organization, catalog
            ),
        )

    async def save_draft(
        self,
        session: AsyncSession,
        organization: Organization,
        live: Catalog | None,
        new: CatalogMembers,
        version_hash: str,
        removed: CatalogRemovals,
        settings: Mapping[str, Any],
        name: str | None = None,
    ) -> Catalog:
        """Make the organization's draft the next catalog these changes publish.

        The new rows aren't current and the draft keeps the settings changes
        without applying them, so live keeps selling as it does until the draft
        is published. An existing draft is replaced, and keeps its ID: drafts are
        only created here, under the catalog lock, so an organization has at most
        one.
        """
        repository = CatalogRepository.from_session(session)
        await repository.lock(organization.id)
        members = await self._next_members(session, organization, live, new, removed)
        draft = await repository.get_draft(organization.id)
        if draft is None:
            draft = await repository.create(
                Catalog(organization=organization, status=CatalogStatus.draft),
                flush=True,
            )
        else:
            await self._clear_draft(
                session,
                draft,
                keep={
                    *(product.id for product in members.products.values()),
                    *(benefit.id for benefit in members.benefits.values()),
                    *(meter.id for meter in members.meters.values()),
                    *(
                        custom_field.id
                        for custom_field in members.custom_fields.values()
                    ),
                },
            )
        await repository.update(
            draft,
            update_dict={
                # Keep a name given from the dashboard when the config has none
                "name": name if name is not None else draft.name,
                "version_hash": version_hash,
                "parent": live,
                "settings": dict(settings),
            },
            flush=True,
        )
        await self._add_members(session, draft, members)
        return draft

    async def discard_draft(self, session: AsyncSession, draft: Catalog) -> None:
        repository = CatalogRepository.from_session(session)
        await repository.lock(draft.organization_id)
        await self._clear_draft(session, draft)
        # A later draft or publish may reach the same contents and hash.
        await repository.update(draft, update_dict={"version_hash": None})
        await repository.soft_delete(draft, flush=True)

    async def _clear_draft(
        self,
        session: AsyncSession,
        draft: Catalog,
        keep: Collection[uuid.UUID] = (),
    ) -> None:
        """Delete the draft's memberships and the rows only it lists, except
        the rows in `keep`, which the next draft lists again."""
        catalog_product_repository = CatalogProductRepository.from_session(session)
        product_repository = ProductRepository.from_session(session)
        for member in await catalog_product_repository.get_all_by_catalog(draft.id):
            if member.product.catalog_id == draft.id and member.product_id not in keep:
                await product_repository.soft_delete(member.product)
        catalog_benefit_repository = CatalogBenefitRepository.from_session(session)
        benefit_repository = BenefitRepository.from_session(session)
        for benefit_member in await catalog_benefit_repository.get_all_by_catalog(
            draft.id
        ):
            if (
                benefit_member.benefit.catalog_id == draft.id
                and benefit_member.benefit_id not in keep
            ):
                await benefit_repository.soft_delete(benefit_member.benefit)
        catalog_meter_repository = CatalogMeterRepository.from_session(session)
        meter_repository = MeterRepository.from_session(session)
        for meter_member in await catalog_meter_repository.get_all_by_catalog(draft.id):
            if (
                meter_member.meter.catalog_id == draft.id
                and meter_member.meter_id not in keep
            ):
                await meter_repository.update(
                    meter_member.meter, update_dict={"deleted_at": utc_now()}
                )
        catalog_custom_field_repository = CatalogCustomFieldRepository.from_session(
            session
        )
        custom_field_repository = CustomFieldRepository.from_session(session)
        for (
            custom_field_member
        ) in await catalog_custom_field_repository.get_all_by_catalog(draft.id):
            if (
                custom_field_member.custom_field.catalog_id == draft.id
                and custom_field_member.custom_field_id not in keep
            ):
                await custom_field_repository.soft_delete(
                    custom_field_member.custom_field
                )
        await catalog_product_repository.delete_by_catalog(draft.id)
        await catalog_benefit_repository.delete_by_catalog(draft.id)
        await catalog_meter_repository.delete_by_catalog(draft.id)
        await catalog_custom_field_repository.delete_by_catalog(draft.id)

    async def _add_members(
        self, session: AsyncSession, catalog: Catalog, members: CatalogMembers
    ) -> None:
        """Make the catalog list these rows. Rows not in a catalog yet were
        created in it."""
        catalog_product_repository = CatalogProductRepository.from_session(session)
        for external_id, product in members.products.items():
            if product.catalog_id is None:
                product.catalog = catalog
            await catalog_product_repository.create(
                CatalogProduct(
                    catalog=catalog, product=product, external_id=external_id
                )
            )
        catalog_benefit_repository = CatalogBenefitRepository.from_session(session)
        for external_id, benefit in members.benefits.items():
            if benefit.catalog_id is None:
                benefit.catalog = catalog
            await catalog_benefit_repository.create(
                CatalogBenefit(
                    catalog=catalog, benefit=benefit, external_id=external_id
                )
            )
        catalog_meter_repository = CatalogMeterRepository.from_session(session)
        for external_id, meter in members.meters.items():
            # A draft lists the live meters too: only its new versions belong to it.
            if meter.catalog_id is None and (
                catalog.status != CatalogStatus.draft or not meter.is_current
            ):
                meter.catalog = catalog
            await catalog_meter_repository.create(
                CatalogMeter(catalog=catalog, meter=meter, external_id=external_id)
            )
        catalog_custom_field_repository = CatalogCustomFieldRepository.from_session(
            session
        )
        for slug, custom_field in members.custom_fields.items():
            # A draft lists the current custom fields too: only its new versions
            # belong to it.
            if custom_field.catalog_id is None and (
                catalog.status != CatalogStatus.draft or not custom_field.is_current
            ):
                custom_field.catalog = catalog
            await catalog_custom_field_repository.create(
                CatalogCustomField(
                    catalog=catalog, custom_field=custom_field, slug=slug
                )
            )

    async def draft_version(
        self, session: AsyncSession, organization: Organization, product: Product
    ) -> tuple[Product, dict[uuid.UUID, uuid.UUID]]:
        """The version an API change to `product` is applied to, before
        `add_to_draft`: the draft's version of its key, or else a new copy. With
        the ID of each copied price by the ID of the price it copies, when it's
        a new copy."""
        draft, key = await self._draft_key(session, organization, product)
        if draft is not None:
            if product.catalog_id == draft.id:
                return product, {}
            existing = await CatalogProductRepository.from_session(
                session
            ).get_products_by_external_ids(
                draft.id,
                [key],
                options=(
                    undefer(Product.is_deletable),
                    *ProductRepository.from_session(session).get_eager_options(),
                ),
            )
            if existing and existing[0].catalog_id == draft.id:
                return existing[0], {}
        copy, prices = copy_product(product)
        session.add(copy)
        await session.flush()
        return copy, {price_id: price.id for price_id, price in prices.items()}

    async def draft_member_version[M: Benefit | Meter | CustomField](
        self, session: AsyncSession, organization: Organization, member: M
    ) -> M:
        """The version an API change to `member` is applied to, before
        `add_to_draft`: the draft's version of its key, or else a new copy."""
        draft, key = await self._draft_key(session, organization, member)
        version: M | None = None
        if draft is not None:
            if member.catalog_id == draft.id:
                return member
            members = await self.get_members(session, organization, draft)
            version = getattr(members, _field(type(member))).get(key)
            if version is not None and version.catalog_id != draft.id:
                version = None
        if version is None:
            version = copy_member(member)
            session.add(version)
            await session.flush()
        # The draft's rows are loaded without the organization their callers read.
        set_committed_value(version, "organization", organization)
        return version

    async def draft_lists(
        self,
        session: AsyncReadSession,
        organization: Organization,
        model: type[Product | Benefit | Meter | CustomField],
        key: str,
    ) -> bool:
        draft = await CatalogRepository.from_session(session).get_draft(organization.id)
        if draft is None:
            return False
        members = await self.get_members(session, organization, draft)
        return key in getattr(members, _field(model))

    async def add_to_draft(
        self,
        session: AsyncSession,
        organization: Organization,
        member: Product | Benefit | Meter | CustomField,
    ) -> bool:
        """Make the organization's draft list this member for its key. The live
        benefits and products using an earlier version of a meter, benefit or
        custom field get a draft version that uses this one, announced as
        created. True when the draft didn't list this version yet."""
        key = _key(member)
        assert key is not None
        created = member.catalog_id is None
        new = CatalogMembers()
        getattr(new, _field(type(member)))[key] = member
        await self._update_draft(session, organization, new, CatalogRemovals())
        return created

    async def remove_from_draft(
        self,
        session: AsyncSession,
        organization: Organization,
        member: Product | Benefit | Meter | CustomField,
    ) -> None:
        """Take this member's key out of the catalog the organization's draft
        publishes, like removing it from the config. The live products using a
        removed benefit or custom field get a draft version without it,
        announced as created. A meter the catalog would still bill or credit
        can't be removed."""
        _, key = await self._draft_key(session, organization, member)
        await self._update_draft(
            session,
            organization,
            CatalogMembers(),
            CatalogRemovals(**{_field(type(member)): [key]}),
        )

    async def _draft_key(
        self,
        session: AsyncSession,
        organization: Organization,
        member: Product | Benefit | Meter | CustomField,
    ) -> tuple[Catalog | None, str]:
        """Under the catalog lock, the organization's draft and the key an API
        change to `member` goes to: the live version or the draft's own."""
        repository = CatalogRepository.from_session(session)
        await repository.lock(organization.id)
        # A publish before the lock may have made the member current.
        await session.refresh(member, {"is_current", "catalog_id"})
        draft = await repository.get_draft(organization.id)
        kind = _field(type(member)).removesuffix("s").replace("_", " ")
        key = _key(member)
        if key is None:
            raise CatalogExternalIDRequired(kind)
        if not member.is_current and (draft is None or member.catalog_id != draft.id):
            raise CatalogVersionNotEditable(kind)
        return draft, key

    async def _update_draft(
        self,
        session: AsyncSession,
        organization: Organization,
        new: CatalogMembers,
        removed: CatalogRemovals,
    ) -> None:
        """Add these new versions and removals to the organization's draft, on top
        of what it already changes. A draft left without changes is discarded.
        The benefits and products that get a new draft version to use the
        draft's versions are announced as created, as config does."""
        live = await self.get_or_create_live(session, organization)
        draft = await CatalogRepository.from_session(session).get_draft(organization.id)
        live_members = await self.get_members(session, organization, live)
        current = (
            live_members
            if draft is None
            else await self.get_members(session, organization, draft)
        )
        settings = {} if draft is None else (draft.settings or {})

        def apply[M: Product | Benefit | Meter | CustomField](
            members: Mapping[str, M], added: Mapping[str, M], dropped: Collection[str]
        ) -> dict[str, M]:
            return {
                key: member for key, member in members.items() if key not in dropped
            } | dict(added)

        members = CatalogMembers(
            products=apply(current.products, new.products, removed.products),
            benefits=apply(current.benefits, new.benefits, removed.benefits),
            meters=apply(current.meters, new.meters, removed.meters),
            custom_fields=apply(
                current.custom_fields, new.custom_fields, removed.custom_fields
            ),
        )
        await self._assert_meters_unused(
            session,
            organization,
            {
                before.meters[key].id
                for before in (live_members, current)
                for key in removed.meters
                if key in before.meters
            },
            members,
        )
        copies = await self._repoint(
            session, organization, live_members, current, members
        )
        removals = CatalogRemovals(
            products=live_members.products.keys() - members.products.keys(),
            benefits=live_members.benefits.keys() - members.benefits.keys(),
            meters=live_members.meters.keys() - members.meters.keys(),
            custom_fields=live_members.custom_fields.keys()
            - members.custom_fields.keys(),
        )
        entries = _entries(members)
        if entries == _entries(live_members) and not settings:
            if draft is not None:
                await self.discard_draft(session, draft)
            return
        _, version_hash = await self.get_next_version_hash(
            session, organization, live, entries, removals, settings
        )
        assert version_hash is not None
        await self.save_draft(
            session, organization, live, members, version_hash, removals, settings
        )
        for benefit in copies.benefits.values():
            await webhook_service.send(
                session, organization, WebhookEventType.benefit_created, benefit
            )
        for product in copies.products.values():
            await webhook_service.send(
                session, organization, WebhookEventType.product_created, product
            )

    async def _assert_meters_unused(
        self,
        session: AsyncReadSession,
        organization: Organization,
        meter_ids: Collection[uuid.UUID],
        members: CatalogMembers,
    ) -> None:
        """Reject removing meters that the draft's catalog, or a product or
        benefit outside the catalog, would still bill or credit, as config
        does."""
        if not meter_ids:
            return
        product_repository = ProductRepository.from_session(session)
        outside = [
            product.id
            for product, _ in await product_repository.get_current_by_meters(
                organization.id, [*meter_ids]
            )
            if product.external_id is None
        ]
        billed = await product_repository.get_all(
            product_repository.get_base_statement().where(
                Product.id.in_(
                    [*(product.id for product in members.products.values()), *outside]
                ),
                ProductRepository.get_metered_by_clause([*meter_ids]),
            )
        )
        credited = {str(meter_id) for meter_id in meter_ids}
        if (
            billed
            or any(
                benefit.type == BenefitType.meter_credit
                and cast(BenefitMeterCreditProperties, benefit.properties)["meter_id"]
                in credited
                for benefit in members.benefits.values()
            )
            or any(
                benefit.external_id is None
                for benefit in await BenefitRepository.from_session(
                    session
                ).get_current_meter_credits_by_meters(organization.id, [*meter_ids])
            )
        ):
            raise CatalogMeterInUse()

    async def _repoint(
        self,
        session: AsyncSession,
        organization: Organization,
        live: CatalogMembers,
        current: CatalogMembers,
        members: CatalogMembers,
    ) -> CatalogMembers:
        """Make the draft's members use each other, like config does: a live
        benefit crediting a meter the draft changes gets a draft version, and
        so does a live product using a meter, benefit or custom field the
        draft changes or removes. They are added to `members`. A removed key
        drops its live version and the draft's own one. Returns those
        versions."""

        def changes[M: Benefit | CustomField | Meter](
            live_rows: Mapping[str, M],
            current_rows: Mapping[str, M],
            rows: Mapping[str, M],
        ) -> tuple[dict[uuid.UUID, M], set[uuid.UUID]]:
            replaced = {
                live_rows[key].id: row
                for key, row in rows.items()
                if key in live_rows and live_rows[key].id != row.id
            }
            removed = {
                row.id
                for before in (live_rows, current_rows)
                for key, row in before.items()
                if key not in rows
            }
            return replaced, removed

        copies = CatalogMembers()
        replaced_meters, _ = changes(live.meters, current.meters, members.meters)
        if replaced_meters:
            for benefit in await BenefitRepository.from_session(
                session
            ).get_current_meter_credits_by_meters(organization.id, [*replaced_meters]):
                key = benefit.external_id
                # The draft has its own version of the key, or removes it.
                if key is None or members.benefits.get(key) is not benefit:
                    continue
                copy = copy_member(benefit)
                set_committed_value(copy, "organization", organization)
                session.add(copy)
                members.benefits[key] = copies.benefits[key] = copy
            for benefit in members.benefits.values():
                if benefit.type != BenefitType.meter_credit:
                    continue
                properties = cast(BenefitMeterCreditProperties, benefit.properties)
                meter = replaced_meters.get(uuid.UUID(properties["meter_id"]))
                if meter is not None:
                    benefit.properties = {**properties, "meter_id": str(meter.id)}

        replaced, removed = changes(live.benefits, current.benefits, members.benefits)
        replaced_fields, removed_fields = changes(
            live.custom_fields, current.custom_fields, members.custom_fields
        )
        if not (
            replaced_meters or replaced or removed or replaced_fields or removed_fields
        ):
            return copies

        repository = ProductRepository.from_session(session)
        drafted = {
            product.id
            for key, product in members.products.items()
            if key not in live.products or live.products[key].id != product.id
        }
        using = {
            product.id
            for product in (
                *await repository.get_current_by_benefits(
                    organization.id, [*replaced, *removed]
                ),
                *await repository.get_current_by_custom_fields(
                    organization.id, [*replaced_fields, *removed_fields]
                ),
                *(
                    product
                    for product, _ in await repository.get_current_by_meters(
                        organization.id, [*replaced_meters]
                    )
                ),
            )
        }
        for product in await repository.get_all(
            repository.get_base_statement()
            .where(Product.id.in_(drafted | using))
            .options(undefer(Product.is_deletable), *repository.get_eager_options())
        ):
            if product.id not in drafted:
                key = product.external_id
                # The draft has its own version of the key, or removes it.
                if key is None or members.products.get(key) is not product:
                    continue
                product, _ = copy_product(product)
                session.add(product)
                members.products[key] = copies.products[key] = product
            product.product_benefits = [
                product_benefit
                for product_benefit in product.product_benefits
                if product_benefit.benefit.id not in removed
            ]
            for product_benefit in product.product_benefits:
                if product_benefit.benefit.id in replaced:
                    product_benefit.benefit = replaced[product_benefit.benefit.id]
            product.attached_custom_fields = [
                attached
                for attached in product.attached_custom_fields
                if attached.custom_field.id not in removed_fields
            ]
            for attached in product.attached_custom_fields:
                if attached.custom_field.id in replaced_fields:
                    attached.custom_field = replaced_fields[attached.custom_field.id]
            for price in product.prices:
                if (
                    isinstance(price, MeteredPrice)
                    and price.meter_id in replaced_meters
                ):
                    price.meter = replaced_meters[price.meter_id]
        await session.flush()
        return copies

    def copy_product_settings(self, product: Product, new_product: Product) -> None:
        """Copy what config doesn't describe onto a product's new version."""
        new_product.is_tax_applicable = product.is_tax_applicable
        new_product.tax_code = product.tax_code
        new_product.product_medias = [
            ProductMedia(file=media.file, order=media.order)
            for media in product.product_medias
        ]


catalog = CatalogService()
