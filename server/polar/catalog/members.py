import hashlib
import json
import uuid
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from typing import Any, cast

from sqlalchemy.orm import undefer
from sqlalchemy.orm.attributes import set_committed_value

from polar.benefit.repository import BenefitRepository
from polar.benefit.strategies.meter_credit.properties import (
    BenefitMeterCreditProperties,
)
from polar.custom_field.repository import CustomFieldRepository
from polar.exceptions import PolarRequestValidationError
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
    Product,
)
from polar.models.benefit import BenefitType
from polar.models.catalog import CatalogStatus
from polar.models.product_price import MeteredPrice
from polar.models.webhook_endpoint import WebhookEventType
from polar.postgres import AsyncReadSession, AsyncSession
from polar.product.repository import ProductRepository
from polar.webhook.service import webhook as webhook_service

from .copy import copy_member, copy_product
from .repository import (
    CatalogBenefitRepository,
    CatalogCustomFieldRepository,
    CatalogMeterRepository,
    CatalogProductRepository,
    CatalogRepository,
)
from .settings import current_settings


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


@dataclass
class CatalogMembers:
    products: dict[str, Product] = field(default_factory=dict)
    benefits: dict[str, Benefit] = field(default_factory=dict)
    meters: dict[str, Meter] = field(default_factory=dict)
    custom_fields: dict[str, CustomField] = field(default_factory=dict)


type CatalogMember = Product | Benefit | Meter | CustomField


def _key(member: CatalogMember) -> str | None:
    return member.slug if isinstance(member, CustomField) else member.external_id


def _members(member: CatalogMember) -> CatalogMembers:
    key = _key(member)
    assert key is not None
    if isinstance(member, Product):
        return CatalogMembers(products={key: member})
    if isinstance(member, Benefit):
        return CatalogMembers(benefits={key: member})
    if isinstance(member, Meter):
        return CatalogMembers(meters={key: member})
    return CatalogMembers(custom_fields={key: member})


def _removals(member: CatalogMember) -> CatalogRemovals:
    key = _key(member)
    assert key is not None
    if isinstance(member, Product):
        return CatalogRemovals(products=[key])
    if isinstance(member, Benefit):
        return CatalogRemovals(benefits=[key])
    if isinstance(member, Meter):
        return CatalogRemovals(meters=[key])
    return CatalogRemovals(custom_fields=[key])


class CatalogMembersService:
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
                membership.external_id: membership.benefit
                for membership in await CatalogBenefitRepository.from_session(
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
                membership.external_id: membership.meter
                for membership in await CatalogMeterRepository.from_session(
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
                membership.slug: membership.custom_field
                for membership in await CatalogCustomFieldRepository.from_session(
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
                membership.external_id: str(membership.product_id)
                for membership in members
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
        await self.add_members(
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

    async def next_members(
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
                membership.external_id: membership.product
                for membership in await CatalogProductRepository.from_session(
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

        The new versions aren't current and the draft keeps the settings changes
        without applying them, so live keeps selling as it does until the draft
        is published. An existing draft is replaced, and keeps its ID: drafts are
        only created here, under the catalog lock, so an organization has at most
        one.
        """
        repository = CatalogRepository.from_session(session)
        await repository.lock(organization.id)
        members = await self.next_members(session, organization, live, new, removed)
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
        await self.add_members(session, draft, members)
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
        """Delete the draft's memberships and the versions only it lists, except
        the versions in `keep`, which the next draft lists again."""
        catalog_product_repository = CatalogProductRepository.from_session(session)
        product_repository = ProductRepository.from_session(session)
        for membership in await catalog_product_repository.get_all_by_catalog(draft.id):
            if (
                membership.product.catalog_id == draft.id
                and membership.product_id not in keep
            ):
                await product_repository.soft_delete(membership.product)
        catalog_benefit_repository = CatalogBenefitRepository.from_session(session)
        benefit_repository = BenefitRepository.from_session(session)
        for benefit_membership in await catalog_benefit_repository.get_all_by_catalog(
            draft.id
        ):
            if (
                benefit_membership.benefit.catalog_id == draft.id
                and benefit_membership.benefit_id not in keep
            ):
                await benefit_repository.soft_delete(benefit_membership.benefit)
        catalog_meter_repository = CatalogMeterRepository.from_session(session)
        meter_repository = MeterRepository.from_session(session)
        for meter_membership in await catalog_meter_repository.get_all_by_catalog(
            draft.id
        ):
            if (
                meter_membership.meter.catalog_id == draft.id
                and meter_membership.meter_id not in keep
            ):
                await meter_repository.update(
                    meter_membership.meter, update_dict={"deleted_at": utc_now()}
                )
        catalog_custom_field_repository = CatalogCustomFieldRepository.from_session(
            session
        )
        custom_field_repository = CustomFieldRepository.from_session(session)
        for (
            custom_field_membership
        ) in await catalog_custom_field_repository.get_all_by_catalog(draft.id):
            if (
                custom_field_membership.custom_field.catalog_id == draft.id
                and custom_field_membership.custom_field_id not in keep
            ):
                await custom_field_repository.soft_delete(
                    custom_field_membership.custom_field
                )
        await catalog_product_repository.delete_by_catalog(draft.id)
        await catalog_benefit_repository.delete_by_catalog(draft.id)
        await catalog_meter_repository.delete_by_catalog(draft.id)
        await catalog_custom_field_repository.delete_by_catalog(draft.id)

    async def add_members(
        self, session: AsyncSession, catalog: Catalog, members: CatalogMembers
    ) -> None:
        """Make the catalog list these members. Members not in a catalog yet were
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

    async def draft_version[M: CatalogMember](
        self, session: AsyncSession, organization: Organization, member: M
    ) -> tuple[M, bool]:
        """The version an API change to `member` is applied to, and whether
        `add_to_draft` must follow it. A change to the version a key uses now goes
        to the version the draft made for that key, or else to a new copy."""
        if not self._is_versioned(organization, member):
            return member, await self._is_draft_version(session, organization, member)
        repository = CatalogRepository.from_session(session)
        await repository.lock(organization.id)
        draft = await repository.get_draft(organization.id)
        if draft is not None:
            existing = await self._get_draft_version(
                session, organization, draft, member
            )
            if existing is not None:
                return existing, True
        return await self._copy(session, organization, member), True

    async def add_to_draft(
        self, session: AsyncSession, organization: Organization, member: CatalogMember
    ) -> None:
        """Make the organization's draft list this member for its key, and make
        the draft's members reference each other."""
        await self._update_draft(
            session, organization, _members(member), CatalogRemovals()
        )

    async def remove_from_draft(
        self, session: AsyncSession, organization: Organization, member: CatalogMember
    ) -> bool:
        """Take this member's key out of the catalog the organization's draft
        publishes. False when the catalog doesn't version the member, which the
        caller then removes itself."""
        if not self._is_versioned(
            organization, member
        ) and not await self._is_draft_version(session, organization, member):
            return False
        await self._update_draft(
            session, organization, CatalogMembers(), _removals(member)
        )
        return True

    def _is_versioned(self, organization: Organization, member: CatalogMember) -> bool:
        """Whether an API change to this member goes to its version in the draft:
        the member is the version its key uses now."""
        return (
            organization.is_catalog_versioning_enabled
            and _key(member) is not None
            and member.is_current
        )

    async def _is_draft_version(
        self,
        session: AsyncReadSession,
        organization: Organization,
        member: CatalogMember,
    ) -> bool:
        if (
            not organization.is_catalog_versioning_enabled
            or member.is_current
            or member.catalog_id is None
            or _key(member) is None
        ):
            return False
        draft = await CatalogRepository.from_session(session).get_draft(organization.id)
        return draft is not None and draft.id == member.catalog_id

    async def _get_draft_version[M: CatalogMember](
        self,
        session: AsyncSession,
        organization: Organization,
        draft: Catalog,
        member: M,
    ) -> M | None:
        key = _key(member)
        assert key is not None
        existing: CatalogMember | None
        if isinstance(member, Product):
            products = await CatalogProductRepository.from_session(
                session
            ).get_products_by_external_ids(
                draft.id,
                [key],
                options=(
                    undefer(Product.is_deletable),
                    *ProductRepository.from_session(session).get_eager_options(),
                ),
            )
            existing = products[0] if products else None
        else:
            members = await self.get_members(session, organization, draft)
            existing = (
                members.benefits
                if isinstance(member, Benefit)
                else members.meters
                if isinstance(member, Meter)
                else members.custom_fields
            ).get(key)
            if existing is not None:
                set_committed_value(existing, "organization", organization)
        if existing is None or existing.catalog_id != draft.id:
            return None
        return cast(M, existing)

    async def _copy[M: CatalogMember](
        self, session: AsyncSession, organization: Organization, member: M
    ) -> M:
        copy: CatalogMember = (
            copy_product(member)
            if isinstance(member, Product)
            else copy_member(member, organization)
        )
        session.add(copy)
        await session.flush()
        return cast(M, copy)

    async def _update_draft(
        self,
        session: AsyncSession,
        organization: Organization,
        new: CatalogMembers,
        removed: CatalogRemovals,
    ) -> None:
        """Add these new versions and removals to the organization's draft, on top
        of what it already changes. A draft left without changes is discarded."""
        live = await self.get_or_create_live(session, organization)
        draft = await CatalogRepository.from_session(session).get_draft(organization.id)
        live_members = await self.get_members(session, organization, live)
        draft_members = (
            CatalogMembers()
            if draft is None
            else await self.get_members(session, organization, draft)
        )
        settings = {} if draft is None else (draft.settings or {})

        def merge[M: CatalogMember](
            live: Mapping[str, M],
            drafted: Mapping[str, M],
            added: Mapping[str, M],
            dropped: Collection[str],
        ) -> tuple[dict[str, M], set[str]]:
            kept = {
                key: member
                for key, member in drafted.items()
                if draft is not None
                and member.catalog_id == draft.id
                and key not in dropped
            } | dict(added)
            gone = set(live) - set(drafted) if draft is not None else set()
            gone |= {key for key in dropped if key in live}
            return kept, gone - set(kept)

        products, removed_products = merge(
            live_members.products,
            draft_members.products,
            new.products,
            removed.products,
        )
        benefits, removed_benefits = merge(
            live_members.benefits,
            draft_members.benefits,
            new.benefits,
            removed.benefits,
        )
        meters, removed_meters = merge(
            live_members.meters, draft_members.meters, new.meters, removed.meters
        )
        custom_fields, removed_custom_fields = merge(
            live_members.custom_fields,
            draft_members.custom_fields,
            new.custom_fields,
            removed.custom_fields,
        )
        members = CatalogMembers(
            products=products,
            benefits=benefits,
            meters=meters,
            custom_fields=custom_fields,
        )
        removals = CatalogRemovals(
            products=removed_products,
            benefits=removed_benefits,
            meters=removed_meters,
            custom_fields=removed_custom_fields,
        )
        for key in removed.meters:
            if key in live_members.meters:
                await self._assert_meter_unused(
                    session, organization, live_members.meters[key], members, removals
                )
        await self._repoint(session, organization, live_members, members, removals)
        entries = CatalogEntries(
            products={key: str(member.id) for key, member in products.items()},
            benefits={key: str(member.id) for key, member in benefits.items()},
            meters={key: str(member.id) for key, member in meters.items()},
            custom_fields={
                key: str(member.id) for key, member in custom_fields.items()
            },
        )
        if not entries and not removals and not settings:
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
        await self._send_draft_webhooks(
            session, organization, draft_members, members, new
        )

    async def _send_draft_webhooks(
        self,
        session: AsyncSession,
        organization: Organization,
        before: CatalogMembers,
        after: CatalogMembers,
        changed: CatalogMembers,
    ) -> None:
        """Send the webhooks config as code sends for a draft: `created` once
        for each version the draft gained, `updated` for one it already had and
        that changed."""
        for key, product in after.products.items():
            previous = before.products.get(key)
            if previous is None or previous.id != product.id:
                await webhook_service.send(
                    session, organization, WebhookEventType.product_created, product
                )
            elif key in changed.products:
                await webhook_service.send(
                    session, organization, WebhookEventType.product_updated, product
                )
        for key, benefit in after.benefits.items():
            previous_benefit = before.benefits.get(key)
            if previous_benefit is None or previous_benefit.id != benefit.id:
                await webhook_service.send(
                    session, organization, WebhookEventType.benefit_created, benefit
                )
            elif key in changed.benefits:
                await webhook_service.send(
                    session, organization, WebhookEventType.benefit_updated, benefit
                )

    async def _assert_meter_unused(
        self,
        session: AsyncReadSession,
        organization: Organization,
        meter: Meter,
        draft_members: CatalogMembers,
        removals: CatalogRemovals,
    ) -> None:
        """Reject removing a live meter that the draft's catalog would still
        bill or credit."""
        for product, _ in await ProductRepository.from_session(
            session
        ).get_current_by_meters(organization.id, [meter.id]):
            key = product.external_id
            if key in removals.products:
                continue
            version = draft_members.products.get(key) if key is not None else None
            if version is None or any(
                isinstance(price, MeteredPrice) and price.meter_id == meter.id
                for price in version.prices
            ):
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "value_error",
                            "loc": ("body", "is_archived"),
                            "msg": "Cannot archive meter that is still attached to active products",
                            "input": True,
                        }
                    ]
                )
        for benefit in await BenefitRepository.from_session(
            session
        ).get_current_meter_credits_by_meters(organization.id, [meter.id]):
            key = benefit.external_id
            if key in removals.benefits:
                continue
            benefit_version = (
                draft_members.benefits.get(key) if key is not None else None
            )
            if benefit_version is None or cast(
                BenefitMeterCreditProperties, benefit_version.properties
            )["meter_id"] == str(meter.id):
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "value_error",
                            "loc": ("body", "is_archived"),
                            "msg": "Cannot archive meter that is still referenced by active benefits",
                            "input": True,
                        }
                    ]
                )

    async def _repoint(
        self,
        session: AsyncSession,
        organization: Organization,
        live_members: CatalogMembers,
        draft_members: CatalogMembers,
        removals: CatalogRemovals,
    ) -> None:
        """Make the draft's members reference each other. A live member the draft
        replaces gives a draft version to each benefit and product that references
        it, added to `draft_members`, and those reference the draft's version instead."""

        def replaced[M: Benefit | Meter | CustomField](
            live: Mapping[str, M], drafted: Mapping[str, M]
        ) -> dict[uuid.UUID, M]:
            return {
                live[key].id: member
                for key, member in drafted.items()
                if key in live and live[key].id != member.id
            }

        meters = replaced(live_members.meters, draft_members.meters)
        if meters:
            for benefit in await BenefitRepository.from_session(
                session
            ).get_current_meter_credits_by_meters(organization.id, list(meters)):
                key = benefit.external_id
                if (
                    key is not None
                    and key not in draft_members.benefits
                    and key not in removals.benefits
                ):
                    draft_members.benefits[key] = await self._copy(
                        session, organization, benefit
                    )
            for benefit in draft_members.benefits.values():
                if benefit.type != BenefitType.meter_credit:
                    continue
                properties = cast(BenefitMeterCreditProperties, benefit.properties)
                meter = meters.get(uuid.UUID(properties["meter_id"]))
                if meter is not None:
                    benefit.properties = {**properties, "meter_id": str(meter.id)}

        benefits = replaced(live_members.benefits, draft_members.benefits)
        custom_fields = replaced(
            live_members.custom_fields, draft_members.custom_fields
        )
        gone_benefits = {
            live_members.benefits[key].id
            for key in removals.benefits
            if key in live_members.benefits
        }
        gone_custom_fields = {
            live_members.custom_fields[key].id
            for key in removals.custom_fields
            if key in live_members.custom_fields
        }
        if not (
            meters or benefits or custom_fields or gone_benefits or gone_custom_fields
        ):
            return

        repository = ProductRepository.from_session(session)
        own = {product.id for product in draft_members.products.values()}
        ids = set(own)
        if benefits or gone_benefits:
            ids |= {
                product.id
                for product in await repository.get_current_by_benefits(
                    organization.id, [*benefits, *gone_benefits]
                )
            }
        if meters:
            ids |= {
                product.id
                for product, _ in await repository.get_current_by_meters(
                    organization.id, list(meters)
                )
            }
        if custom_fields or gone_custom_fields:
            ids |= {
                product.id
                for product in await repository.get_current_by_custom_fields(
                    organization.id, [*custom_fields, *gone_custom_fields]
                )
            }
        for product in await repository.get_all(
            repository.get_base_statement()
            .where(Product.id.in_(ids))
            .options(
                undefer(Product.is_deletable),
                *repository.get_eager_options(),
            )
        ):
            if product.id not in own:
                key = product.external_id
                if (
                    key is None
                    or key in draft_members.products
                    or key in removals.products
                ):
                    continue
                product = await self._copy(session, organization, product)
                draft_members.products[key] = product
            product.product_benefits = [
                product_benefit
                for product_benefit in product.product_benefits
                if product_benefit.benefit_id not in gone_benefits
            ]
            product.attached_custom_fields = [
                attached
                for attached in product.attached_custom_fields
                if attached.custom_field_id not in gone_custom_fields
            ]
            for product_benefit in product.product_benefits:
                benefit_version = benefits.get(product_benefit.benefit_id)
                if benefit_version is not None:
                    product_benefit.benefit = benefit_version
            for price in product.prices:
                if isinstance(price, MeteredPrice):
                    meter_version = meters.get(price.meter_id)
                    if meter_version is not None:
                        price.meter = meter_version
            for attached in product.attached_custom_fields:
                custom_field_version = custom_fields.get(attached.custom_field_id)
                if custom_field_version is not None:
                    attached.custom_field = custom_field_version
        await session.flush()


catalog_members = CatalogMembersService()
