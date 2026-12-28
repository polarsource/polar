import builtins
import uuid
from collections.abc import Mapping, Sequence

from polar.auth.models import Agent, AuthSubject, User
from polar.auth.permission import OrganizationPermission
from polar.auth.scope import Scope
from polar.authz.service import assert_organization_permission
from polar.benefit.repository import BenefitRepository
from polar.checkout_link.repository import CheckoutLinkRepository
from polar.custom_field.repository import CustomFieldRepository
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
)
from polar.models.catalog import CatalogStatus
from polar.models.webhook_endpoint import WebhookEventType
from polar.oauth2.exceptions import InsufficientScopeError
from polar.postgres import AsyncSession
from polar.product.repository import ProductRepository
from polar.product.service import product as product_service
from polar.webhook.service import webhook as webhook_service

from .repository import (
    CatalogProductRepository,
    CatalogRepository,
)
from .service import (
    CatalogMembers,
    CatalogMissingCurrency,
    CatalogNotDraft,
    CatalogUniqueAggregationUnsupported,
    current_settings,
)
from .service import catalog as catalog_service


def _ids(rows: Mapping[str, Benefit | Meter | CustomField]) -> dict[str, uuid.UUID]:
    return {external_id: row.id for external_id, row in rows.items()}


class CatalogPublishService:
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
        repository = CatalogRepository.from_session(session)
        await repository.lock(organization.id)
        await self._assert_still_draft(session, draft)
        live = await repository.get_live(organization.id)

        members = await catalog_service.get_members(session, organization, draft)
        live_members = await catalog_service.get_members(session, organization, live)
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
            await catalog_service.update_settings(session, organization, settings)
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
                or await catalog_service.get_default_name(session, organization),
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
            await catalog_service.get_catalog_benefits(session, organization, live)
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
            await catalog_service.get_catalog_meters(session, organization, live)
        ).items():
            next_meter = members.meters.get(external_id)
            if next_meter is not None and next_meter.id == meter.id:
                continue
            await meter_repository.update(
                meter, update_dict={"is_current": False}, flush=True
            )
        custom_field_repository = CustomFieldRepository.from_session(session)
        for slug, custom_field in (
            await catalog_service.get_catalog_custom_fields(session, organization, live)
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


catalog_publish = CatalogPublishService()
