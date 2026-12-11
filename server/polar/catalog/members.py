import hashlib
import json
import uuid
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from typing import Any

from polar.benefit.repository import BenefitRepository
from polar.custom_field.repository import CustomFieldRepository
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
from polar.models.catalog import CatalogStatus
from polar.postgres import AsyncReadSession, AsyncSession
from polar.product.repository import ProductRepository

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

    async def add_members(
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


catalog_members = CatalogMembersService()
