import builtins
import uuid
from collections import defaultdict
from collections.abc import Mapping, Sequence
from typing import Any, Literal

from pydantic import MISSING
from sqlalchemy import select
from sqlalchemy.exc import MultipleResultsFound
from sqlalchemy.orm import contains_eager, selectinload, undefer

from polar.auth.models import Agent, AuthSubject
from polar.auth.permission import OrganizationPermission
from polar.authz.service import (
    assert_organization_permission,
    assert_resource_permission,
    get_accessible_org_ids,
)
from polar.authz.types import AccessibleOrganizationID
from polar.benefit.service import benefit as benefit_service
from polar.catalog.copy import omitted_columns
from polar.catalog.repository import CatalogRepository
from polar.catalog.service import CatalogArchiveNotSupported
from polar.catalog.service import catalog as catalog_service
from polar.checkout_link.repository import CheckoutLinkRepository
from polar.custom_field.service import custom_field as custom_field_service
from polar.customer_meter.repository import CustomerMeterRepository
from polar.declarative_config.guard import (
    DeclarativeConfigManaged,
    assert_catalog_editable,
)
from polar.enums import SubscriptionRecurringInterval
from polar.exceptions import (
    NotPermitted,
    PolarError,
    PolarRequestValidationError,
    ValidationError,
)
from polar.file.service import file as file_service
from polar.kit.db.postgres import AsyncReadSession, AsyncSession
from polar.kit.external_id import require_external_id
from polar.kit.metadata import MetadataQuery, apply_metadata_clause
from polar.kit.pagination import PaginationParams
from polar.kit.repository import Options
from polar.kit.sorting import Sorting
from polar.meter.repository import MeterRepository
from polar.models import (
    Benefit,
    Organization,
    OrganizationRiskSignal,
    Platform,
    Product,
    ProductBenefit,
    ProductMedia,
    ProductPrice,
    ProductVisibility,
    User,
)
from polar.models.catalog import CatalogStatus
from polar.models.organization import OrganizationStatus
from polar.models.product_custom_field import ProductCustomField
from polar.models.product_price import ProductPriceSource
from polar.models.webhook_endpoint import WebhookEventType
from polar.organization.repository import OrganizationRepository
from polar.organization.resolver import get_payload_organization
from polar.organization_review.repository import OrganizationRiskSignalRepository
from polar.organization_review.risk_signal import risk_signal as risk_signal_service
from polar.organization_review.schemas import ReviewContext
from polar.product.guard import (
    is_custom_price,
    is_fixed_price,
    is_metered_price,
    is_seat_price,
    is_static_price,
    is_unit_price,
)
from polar.product.repository import ProductRepository
from polar.webhook.service import webhook as webhook_service
from polar.worker import enqueue_job

from .legacy_schemas import ProductUpdate as LegacyProductUpdate
from .name_check import FLAGGED_PRODUCT_PHRASES
from .schemas import (
    ExistingProductPrice,
    ProductCreate,
    ProductFlaggedNameReport,
    ProductPriceCreate,
    ProductPriceMeteredCreateBase,
    ProductPriceMeteredTiersCreate,
    ProductPriceSeatBasedCreate,
    ProductPriceUnitBasedCreate,
    ProductUpdate,
)
from .sorting import ProductSortProperty


class ProductError(PolarError): ...


class ProductNotDeletable(ProductError):
    def __init__(self, product_id: uuid.UUID) -> None:
        self.product_id = product_id
        message = (
            "This product has orders, subscriptions, trials or discounts "
            "and cannot be deleted. Archive it instead."
        )
        super().__init__(message, 409)


class AmbiguousExternalProductID(ProductError):
    def __init__(self, external_id: str) -> None:
        self.external_id = external_id
        super().__init__(
            "Several products across your organizations share this external ID. "
            "Use an organization-scoped token, the Polar product ID, "
            "or a unique external ID to disambiguate.",
            409,
        )


class _SavepointRollback(Exception):
    """Sentinel used to trigger a nested savepoint rollback while accumulating
    validation errors, without changing the observable control flow."""


class ProductService:
    async def list(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        *,
        id: Sequence[uuid.UUID] | None = None,
        external_id: Sequence[str] | None = None,
        organization_id: Sequence[uuid.UUID] | None = None,
        catalog_id: Sequence[uuid.UUID] | None = None,
        catalog_status: Sequence[CatalogStatus] | None = None,
        query: str | None = None,
        is_archived: bool | None = None,
        is_recurring: bool | None = None,
        visibility: Sequence[ProductVisibility] | None = None,
        benefit_id: Sequence[uuid.UUID] | None = None,
        meter_id: Sequence[uuid.UUID] | None = None,
        custom_field_slug: Sequence[str] | None = None,
        metadata: MetadataQuery | None = None,
        pagination: PaginationParams,
        sorting: Sequence[Sorting[ProductSortProperty]] = (
            (ProductSortProperty.created_at, True),
        ),
    ) -> tuple[Sequence[Product], int]:
        repository = ProductRepository.from_session(session)
        org_ids = await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.products_read
        )
        statement = repository.get_statement_by_org_ids(org_ids).join(
            ProductPrice,
            onclause=(
                ProductPrice.id
                == select(ProductPrice)
                .correlate(Product)
                .with_only_columns(ProductPrice.id)
                .where(
                    ProductPrice.product_id == Product.id,
                    ~ProductPrice.is_archived,
                    ~ProductPrice.is_deleted,
                )
                .order_by(ProductPrice.created_at.asc())
                .limit(1)
                .scalar_subquery()
            ),
            isouter=True,
        )

        if id is not None:
            statement = statement.where(Product.id.in_(id))

        if catalog_id is not None or catalog_status is not None:
            statement = repository.apply_catalog_filter(
                statement, org_ids, catalog_id, catalog_status
            )

        if external_id is not None:
            statement = statement.where(Product.external_id.in_(external_id))

        if organization_id is not None:
            statement = statement.where(Product.organization_id.in_(organization_id))

        if query is not None:
            statement = statement.where(Product.name.ilike(f"%{query}%"))

        if is_archived is not None:
            statement = statement.where(Product.is_archived.is_(is_archived))

        if is_recurring is not None:
            statement = statement.where(Product.is_recurring.is_(is_recurring))

        if visibility is not None:
            statement = statement.where(Product.visibility.in_(visibility))

        if benefit_id is not None:
            statement = (
                statement.join(Product.product_benefits)
                .where(ProductBenefit.benefit_id.in_(benefit_id))
                .options(contains_eager(Product.product_benefits))
            )

        if meter_id is not None:
            statement = statement.where(repository.get_metered_by_clause(meter_id))

        if custom_field_slug is not None:
            statement = statement.where(
                repository.get_custom_field_attached_clause(custom_field_slug)
            )

        if metadata is not None:
            statement = apply_metadata_clause(Product, statement, metadata)

        statement = repository.apply_sorting(statement, sorting)

        statement = statement.options(
            undefer(Product.is_deletable),
            selectinload(Product.product_medias),
            selectinload(Product.attached_custom_fields),
        )

        return await repository.paginate(
            statement, limit=pagination.limit, page=pagination.page
        )

    async def get(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        id: uuid.UUID,
    ) -> Product | None:
        repository = ProductRepository.from_session(session)
        org_ids = await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.products_read
        )
        statement = (
            repository.get_statement_by_org_ids(org_ids)
            .where(Product.id == id)
            .options(undefer(Product.is_deletable), *repository.get_eager_options())
        )
        return await repository.get_one_or_none(statement)

    async def get_external(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        external_id: str,
    ) -> Product | None:
        repository = ProductRepository.from_session(session)
        org_ids = await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.products_read
        )
        statement = (
            repository.get_statement_by_org_ids(org_ids)
            .where(Product.external_id == external_id, Product.is_current)
            .options(undefer(Product.is_deletable), *repository.get_eager_options())
        )
        try:
            return await repository.get_one_or_none(statement)
        except MultipleResultsFound as e:
            raise AmbiguousExternalProductID(external_id) from e

    async def get_by_external_ids(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        external_ids: Sequence[str],
    ) -> Sequence[Product]:
        repository = ProductRepository.from_session(session)
        org_ids = await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.products_read
        )
        statement = (
            repository.get_statement_by_org_ids(org_ids)
            .where(Product.external_id.in_(external_ids), Product.is_current)
            .options(undefer(Product.external_id), *repository.get_eager_options())
        )
        return await repository.get_all(statement)

    async def resolve_meter_versions(
        self,
        session: AsyncReadSession,
        product: Product,
        customer_id: uuid.UUID,
        *,
        options: Options = (),
    ) -> Product | None:
        """Return the version of `product` to sell to the customer.

        A version is compatible when, for each meter it bills or credits, the
        customer has no customer meter with that meter's `external_id`, or has
        one on that exact meter version.

        Return `product` if it's compatible. Otherwise return the latest
        published compatible version, archived or not, or `None` if there's none.
        """
        repository = ProductRepository.from_session(session)
        customer_meter_repository = CustomerMeterRepository.from_session(session)

        # A current product only uses current meters.
        if (
            product.is_current
            and not await customer_meter_repository.has_previous_meter_versions(
                customer_id
            )
        ):
            return product

        async def get_compatible(products: Sequence[Product]) -> Product | None:
            meters = await repository.get_meters([product.id for product in products])
            external_ids = {
                external_id
                for product_meters in meters.values()
                for external_id in product_meters
            }
            if not external_ids:
                return products[0] if products else None
            versions = await customer_meter_repository.get_meter_versions(
                customer_id, external_ids
            )
            for candidate in products:
                if all(
                    meter_id in versions.get(external_id, {meter_id})
                    for external_id, meter_id in meters.get(candidate.id, {}).items()
                ):
                    return candidate
            return None

        if await get_compatible([product]) is not None:
            return product
        return await get_compatible(
            await repository.get_other_published_versions(product, options=options)
        )

    async def report_flagged_name(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        product: Product,
        report: ProductFlaggedNameReport,
    ) -> None:
        await assert_resource_permission(
            session, auth_subject, product, OrganizationPermission.products_manage
        )
        errors: list[ValidationError] = [
            {
                "type": "value_error",
                "loc": ("body", "attempts", index, "category"),
                "msg": "Unknown name check category.",
                "input": attempt.category,
            }
            for index, attempt in enumerate(report.attempts)
            if attempt.category not in FLAGGED_PRODUCT_PHRASES
        ]
        if errors:
            raise PolarRequestValidationError(errors)

        await ProductRepository.from_session(session).get_by_id(
            product.id, for_update=True
        )
        repository = OrganizationRiskSignalRepository.from_session(session)
        if await repository.has_flagged_product_name(
            product.organization_id, product.id
        ):
            return

        product_name = product.name.strip().casefold()
        kept = any(
            attempt.name.strip().casefold() == product_name
            for attempt in report.attempts
        )
        names = [attempt.name for attempt in report.attempts]
        if not kept:
            names.append(product.name)
        await risk_signal_service.record(
            session,
            product.organization,
            source=OrganizationRiskSignal.Source.POLAR,
            type=(
                OrganizationRiskSignal.Type.FLAGGED_PRODUCT_NAME_KEPT
                if kept
                else OrganizationRiskSignal.Type.FLAGGED_PRODUCT_NAME_RENAMED
            ),
            risk_level=OrganizationRiskSignal.RiskLevel.UNKNOWN,
            description=" → ".join(names),
            payload={
                "attempts": [
                    attempt.model_dump(mode="json") for attempt in report.attempts
                ],
                "product_id": str(product.id),
                "product_name": product.name,
            },
        )

    async def create(
        self,
        session: AsyncSession,
        create_schema: ProductCreate,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        *,
        notify: bool = True,
        declarative_config: bool = False,
    ) -> Product:
        """``notify=False`` skips the webhook and the organization re-review, for
        bulk internal writes such as a catalog import."""
        repository = ProductRepository.from_session(session)
        organization = await get_payload_organization(
            session, auth_subject, create_schema
        )
        await assert_organization_permission(
            session,
            auth_subject,
            organization.id,
            OrganizationPermission.products_manage,
        )
        if not declarative_config and organization.is_config_as_code_enabled:
            raise DeclarativeConfigManaged()
        in_draft = not declarative_config and organization.is_catalog_versioning_enabled
        if in_draft:
            require_external_id(create_schema)

        await CatalogRepository.from_session(session).lock(organization.id)
        if (
            await repository.count_by_organization_id(organization.id)
            >= organization.products_limit
        ):
            raise NotPermitted(
                f"Organization has reached its limit of {organization.products_limit} products."
            )

        live: Product | None = None
        if create_schema.external_id is not MISSING:
            if in_draft:
                await catalog_service.assert_not_in_draft(
                    session, organization, Product, create_schema.external_id
                )
            live = await repository.get_by_external_id_and_organization(
                create_schema.external_id,
                organization.id,
                options=repository.get_eager_options(),
            )
            if live is not None and (not in_draft or live.is_archived):
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "value_error",
                            "loc": ("body", "external_id"),
                            "msg": "A product with this external ID already exists.",
                            "input": create_schema.external_id,
                        }
                    ]
                )

        inherited: dict[str, Any] = {}
        if live is not None:
            self._validate_same_cycles(live, create_schema)
            inherited = self._inherited_values(live, create_schema)

        errors: list[ValidationError] = []
        prices, _, _, prices_errors = await self.get_validated_prices(
            session,
            organization,
            create_schema.prices,
            create_schema.recurring_interval,
            None,
            auth_subject,
            declarative_config=declarative_config,
        )
        errors.extend(prices_errors)

        product = await repository.create(
            Product(
                organization=organization,
                prices=prices,
                all_prices=prices,
                is_current=not in_draft,
                **{
                    "product_benefits": [],
                    "product_medias": [],
                    "attached_custom_fields": [],
                    **create_schema.model_dump(
                        exclude={
                            "organization_id",
                            "prices",
                            "medias",
                            "attached_custom_fields",
                        },
                        by_alias=True,
                    ),
                    **inherited,
                },
            ),
            flush=True,
        )
        assert product.id is not None

        if create_schema.medias is not None:
            for order, file_id in enumerate(create_schema.medias):
                file = await file_service.get_selectable_product_media_file(
                    session, file_id, organization_id=product.organization_id
                )
                if file is None:
                    errors.append(
                        {
                            "type": "value_error",
                            "loc": ("body", "medias", order),
                            "msg": "File does not exist or is not yet uploaded.",
                            "input": file_id,
                        }
                    )
                    continue
                product.product_medias.append(ProductMedia(file=file, order=order))

        for order, attached_custom_field in enumerate(
            create_schema.attached_custom_fields
        ):
            custom_field = await custom_field_service.get_by_organization_and_id(
                session,
                attached_custom_field.custom_field_id,
                organization.id,
            )
            if custom_field is None:
                errors.append(
                    {
                        "type": "value_error",
                        "loc": ("body", "attached_custom_fields", order),
                        "msg": "Custom field does not exist.",
                        "input": attached_custom_field.custom_field_id,
                    }
                )
                continue
            product.attached_custom_fields.append(
                ProductCustomField(
                    custom_field=custom_field,
                    order=order,
                    required=attached_custom_field.required,
                )
            )

        if errors:
            raise PolarRequestValidationError(errors)

        await session.flush()

        if in_draft:
            await catalog_service.add_to_draft(session, organization, product)
        if notify:
            await self.notify_created(session, product)

        return product

    def _validate_same_cycles(
        self, live: Product, create_schema: ProductCreate
    ) -> None:
        """The billing and meter cycles can't change between versions."""
        sent = create_schema.model_fields_set
        compared = ["recurring_interval"]
        if "recurring_interval_count" in sent:
            compared.append("recurring_interval_count")
        if "meter_interval" in sent:
            compared.extend(("meter_interval", "meter_interval_count"))
        for name in compared:
            value = getattr(create_schema, name)
            if value != getattr(live, name):
                cycle = "meter cycle" if "meter" in name else "billing interval"
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "value_error",
                            "loc": ("body", name),
                            "msg": f"The {cycle} of an existing product can't be changed.",
                            "input": value,
                        }
                    ]
                )

    def _inherited_values(
        self, live: Product, create_schema: ProductCreate
    ) -> dict[str, Any]:
        """What the next version of `live` takes from it: its benefits, its
        billing and meter cycles, and everything the request doesn't set."""
        sent = create_schema.model_fields_set
        # An interval and its count are only valid together.
        trial = {"trial_interval", "trial_interval_count"}
        inherited = {
            **omitted_columns(
                live,
                create_schema,
                exclude=trial if trial & sent else (),
            ),
            "recurring_interval_count": live.recurring_interval_count,
            "meter_interval": live.meter_interval,
            "meter_interval_count": live.meter_interval_count,
            "product_benefits": [
                ProductBenefit(
                    benefit=product_benefit.benefit, order=product_benefit.order
                )
                for product_benefit in live.product_benefits
            ],
        }
        if "medias" not in sent:
            inherited["product_medias"] = [
                ProductMedia(file=media.file, order=media.order)
                for media in live.product_medias
            ]
        if "attached_custom_fields" not in sent:
            inherited["attached_custom_fields"] = [
                ProductCustomField(
                    custom_field=attached.custom_field,
                    order=attached.order,
                    required=attached.required,
                )
                for attached in live.attached_custom_fields
            ]
        return inherited

    async def update(
        self,
        session: AsyncSession,
        product: Product,
        update_schema: ProductUpdate,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        *,
        declarative_config: bool = False,
    ) -> Product:
        await assert_resource_permission(
            session, auth_subject, product, OrganizationPermission.products_manage
        )
        if not declarative_config:
            await assert_catalog_editable(session, product.organization_id)
            if product.organization.is_catalog_versioning_enabled:
                if update_schema.is_archived is True:
                    raise CatalogArchiveNotSupported()
                await catalog_service.assert_in_draft(
                    session, product.organization, product
                )

        errors: list[ValidationError] = []

        if (
            update_schema.external_id is not MISSING
            and update_schema.external_id != product.external_id
        ):
            repository = ProductRepository.from_session(session)
            if product.external_id is not None:
                errors.append(
                    {
                        "type": "value_error",
                        "loc": ("body", "external_id"),
                        "msg": "Product external ID cannot be updated.",
                        "input": update_schema.external_id,
                    }
                )
            elif await repository.get_by_external_id_and_organization(
                update_schema.external_id, product.organization_id
            ):
                errors.append(
                    {
                        "type": "value_error",
                        "loc": ("body", "external_id"),
                        "msg": "A product with this external ID already exists.",
                        "input": update_schema.external_id,
                    }
                )

        # Validate prices
        existing_prices = set(product.prices)
        added_prices: list[ProductPrice] = []
        if update_schema.prices is not MISSING:
            (
                _,
                existing_prices,
                added_prices,
                prices_errors,
            ) = await self.get_validated_prices(
                session,
                product.organization,
                update_schema.prices,
                product.recurring_interval,
                product,
                auth_subject,
                declarative_config=declarative_config,
            )
            errors.extend(prices_errors)

        if isinstance(update_schema, LegacyProductUpdate):
            for field in ("recurring_interval", "recurring_interval_count"):
                value = getattr(update_schema, field)
                if value is not MISSING and value != getattr(product, field):
                    errors.append(
                        {
                            "type": "value_error",
                            "loc": ("body", field),
                            "msg": "Recurring interval cannot be changed.",
                            "input": value,
                        }
                    )

        # Prevent trying to add trial configuration to non-recurring products
        if (
            update_schema.trial_interval is not None
            or update_schema.trial_interval_count is not None
        ) and product.recurring_interval is None:
            errors.extend(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "trial_interval"),
                        "msg": "Trial configuration is only supported on recurring products.",
                        "input": update_schema.trial_interval,
                    },
                    {
                        "type": "value_error",
                        "loc": ("body", "trial_interval_count"),
                        "msg": "Trial configuration is only supported on recurring products.",
                        "input": update_schema.trial_interval_count,
                    },
                ]
            )

        if update_schema.medias is not MISSING:
            # Lock the product row and reload product_medias. Two transactions
            # otherwise both delete the rows and insert the same order values.
            await session.refresh(product, {"product_medias"}, with_for_update=True)
            medias_errors: list[ValidationError] = []
            try:
                async with session.begin_nested():
                    product.medias = []
                    await session.flush()

                    for order, file_id in enumerate(update_schema.medias):
                        file = await file_service.get_selectable_product_media_file(
                            session, file_id, organization_id=product.organization_id
                        )
                        if file is None:
                            medias_errors.append(
                                {
                                    "type": "value_error",
                                    "loc": ("body", "medias", order),
                                    "msg": "File does not exist or is not yet uploaded.",
                                    "input": file_id,
                                }
                            )
                            continue
                        product.product_medias.append(
                            ProductMedia(file=file, order=order)
                        )

                    if medias_errors:
                        raise _SavepointRollback()
            except _SavepointRollback:
                errors.extend(medias_errors)

        if update_schema.attached_custom_fields is not MISSING:
            # Lock the product row and reload attached_custom_fields. Two
            # transactions otherwise both delete the rows and insert order=0.
            await session.refresh(
                product,
                {"attached_custom_fields", "organization_id"},
                with_for_update=True,
            )
            attached_custom_fields_errors: list[ValidationError] = []
            try:
                async with session.begin_nested():
                    product.attached_custom_fields = []
                    await session.flush()

                    for order, attached_custom_field in enumerate(
                        update_schema.attached_custom_fields
                    ):
                        custom_field = (
                            await custom_field_service.get_by_organization_and_id(
                                session,
                                attached_custom_field.custom_field_id,
                                product.organization_id,
                            )
                        )
                        if custom_field is None:
                            attached_custom_fields_errors.append(
                                {
                                    "type": "value_error",
                                    "loc": ("body", "attached_custom_fields", order),
                                    "msg": "Custom field does not exist.",
                                    "input": attached_custom_field.custom_field_id,
                                }
                            )
                            continue
                        product.attached_custom_fields.append(
                            ProductCustomField(
                                custom_field=custom_field,
                                order=order,
                                required=attached_custom_field.required,
                            )
                        )

                    if attached_custom_fields_errors:
                        raise _SavepointRollback()
            except _SavepointRollback:
                errors.extend(attached_custom_fields_errors)

        if errors:
            raise PolarRequestValidationError(errors)

        if product.is_archived and update_schema.is_archived is False:
            product = await self._unarchive(product)

        if update_schema.name is not MISSING and update_schema.name != product.name:
            product.name = update_schema.name
        if (
            update_schema.description is not None
            and update_schema.description != product.description
        ):
            product.description = update_schema.description

        deleted_prices = set(product.prices) - existing_prices
        for deleted_price in deleted_prices:
            deleted_price.is_archived = True

        if update_schema.is_archived is True:
            product = await self._archive(session, product)

        if update_schema.trial_payment_setup_required is not MISSING:
            product.trial_payment_setup_required = (
                update_schema.trial_payment_setup_required
            )

        for attr, value in update_schema.model_dump(
            exclude_unset=True,
            exclude={
                "prices",
                "medias",
                "attached_custom_fields",
                "trial_payment_setup_required",
            },
            by_alias=True,
        ).items():
            setattr(product, attr, value)

        session.add(product)
        await session.flush()

        await session.refresh(product, {"prices", "all_prices"})

        if (
            (
                update_schema.attached_custom_fields is not MISSING
                or update_schema.prices is not MISSING
            )
            and not declarative_config
            and product.organization.is_catalog_versioning_enabled
        ):
            # Swap live custom fields and meters for the draft's versions of them.
            await catalog_service.add_to_draft(session, product.organization, product)

        await self.notify_updated(session, product)
        self._enqueue_organization_review(product)

        return product

    async def update_benefits(
        self,
        session: AsyncSession,
        product: Product,
        benefits: Sequence[uuid.UUID],
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        *,
        notify: bool = True,
        declarative_config: bool = False,
    ) -> tuple[Product, set[Benefit], set[Benefit]]:
        """``notify=False`` skips the ``product.updated`` webhook, for a product
        whose ``product.created`` is still to be sent."""
        await assert_resource_permission(
            session, auth_subject, product, OrganizationPermission.products_manage
        )
        if not declarative_config:
            await assert_catalog_editable(session, product.organization_id)
            if product.organization.is_catalog_versioning_enabled:
                await catalog_service.assert_in_draft(
                    session, product.organization, product
                )

        previous_benefits = set(product.benefits)
        new_benefits: set[Benefit] = set()

        new_product_benefits: list[ProductBenefit] = []
        for order, benefit_id in enumerate(benefits):
            benefit = await benefit_service.get(session, auth_subject, benefit_id)
            if benefit is None:
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "value_error",
                            "loc": ("body", "benefits", order),
                            "msg": "Benefit does not exist.",
                            "input": benefit_id,
                        }
                    ]
                )
            if benefit.organization_id != product.organization_id:
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "value_error",
                            "loc": ("body", "benefits", order),
                            "msg": "Benefit must be on the same organization as the product.",
                            "input": benefit_id,
                        }
                    ]
                )
            if not benefit.selectable and benefit not in previous_benefits:
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "value_error",
                            "loc": ("body", "benefits", order),
                            "msg": "Benefit is not selectable.",
                            "input": benefit_id,
                        }
                    ]
                )
            new_benefits.add(benefit)
            new_product_benefits.append(ProductBenefit(benefit=benefit, order=order))

        # Remove all previous benefits: flush to actually remove them
        product.product_benefits = []
        session.add(product)
        await session.flush()

        # Set the new benefits
        product.product_benefits = new_product_benefits

        added_benefits = new_benefits - previous_benefits
        deleted_benefits = previous_benefits - new_benefits

        for deleted_benefit in deleted_benefits:
            if not deleted_benefit.selectable:
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "value_error",
                            "loc": (
                                "body",
                                "benefits",
                            ),
                            "msg": "Benefit is not selectable.",
                            "input": deleted_benefit.id,
                        }
                    ]
                )

        session.add(product)

        if added_benefits or deleted_benefits:
            enqueue_job(
                "subscription.subscription.update_product_benefits_grants", product.id
            )
            enqueue_job("order.update_product_benefits_grants", product.id)
            enqueue_job("customer_seat.update_product_benefits_grants", product.id)
            # A pure reorder (no added/deleted benefits) does not change the
            # risk profile, so it does not warrant a review.
            self._enqueue_organization_review(product)

        if (
            not declarative_config
            and product.organization.is_catalog_versioning_enabled
        ):
            # Swap attached live benefits for the draft's versions of them.
            await catalog_service.add_to_draft(session, product.organization, product)

        if notify:
            await self.notify_updated(session, product)

        return product, added_benefits, deleted_benefits

    async def delete(
        self,
        session: AsyncSession,
        product: Product,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
    ) -> Product:
        await assert_resource_permission(
            session, auth_subject, product, OrganizationPermission.products_manage
        )
        await assert_catalog_editable(session, product.organization_id)
        if product.organization.is_catalog_versioning_enabled:
            await catalog_service.remove_from_draft(
                session, product.organization, product
            )
            return product

        if not product.is_deletable:
            raise ProductNotDeletable(product.id)

        if not product.is_archived:
            product = await self._archive(session, product)

        repository = ProductRepository.from_session(session)
        return await repository.soft_delete(product)

    async def get_validated_prices(
        self,
        session: AsyncSession,
        organization: Organization,
        prices_schema: Sequence[ExistingProductPrice | ProductPriceCreate],
        recurring_interval: SubscriptionRecurringInterval | None,
        product: Product | None,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        source: ProductPriceSource = ProductPriceSource.catalog,
        error_prefix: tuple[str, ...] = ("body", "prices"),
        *,
        declarative_config: bool = False,
    ) -> tuple[
        builtins.list[ProductPrice],
        builtins.set[ProductPrice],
        builtins.list[ProductPrice],
        builtins.list[ValidationError],
    ]:
        meter_repository = MeterRepository.from_session(session)
        meter_org_ids = {AccessibleOrganizationID(organization.id)}
        prices: list[ProductPrice] = []
        prices_per_currency = defaultdict[str, list[tuple[ProductPrice, int]]](list)
        existing_prices: set[ProductPrice] = set()
        added_prices: list[ProductPrice] = []
        errors: list[ValidationError] = []

        for index, price_schema in enumerate(prices_schema):
            if isinstance(price_schema, ExistingProductPrice):
                assert product is not None
                price = product.get_price(price_schema.id)
                if price is None:
                    errors.append(
                        {
                            "type": "value_error",
                            "loc": (*error_prefix, index),
                            "msg": "Price does not exist.",
                            "input": price_schema.id,
                        }
                    )
                    continue
                existing_prices.add(price)
            else:
                price = self.build_price(price_schema, product, source)
                if is_metered_price(price) and isinstance(
                    price_schema, ProductPriceMeteredCreateBase
                ):
                    if recurring_interval is None:
                        errors.append(
                            {
                                "type": "value_error",
                                "loc": (*error_prefix, index),
                                "msg": "Metered pricing is not supported on one-time products.",
                                "input": price_schema,
                            }
                        )
                        continue

                    price.meter = await meter_repository.get_readable_by_id(
                        price_schema.meter_id, meter_org_ids
                    )
                    if price.meter is None:
                        errors.append(
                            {
                                "type": "value_error",
                                "loc": (*error_prefix, index, "meter_id"),
                                "msg": "Meter does not exist.",
                                "input": price_schema.meter_id,
                            }
                        )
                        continue
                added_prices.append(price)
            prices.append(price)
            prices_per_currency[price.price_currency].append((price, index))

        if len(prices) < 1:
            errors.append(
                {
                    "type": "too_short",
                    "loc": error_prefix,
                    "msg": "At least one price is required.",
                    "input": prices_schema,
                }
            )

        errors.extend(
            self.validate_price_structure(
                prices_per_currency, prices_schema, error_prefix
            )
        )

        # Config checks prices against the currency it publishes, which a draft
        # doesn't make the organization's yet.
        if (
            not declarative_config
            and organization.default_presentment_currency not in prices_per_currency
        ):
            errors.append(
                {
                    "type": "value_error",
                    "loc": error_prefix,
                    "msg": "The organization's default presentment currency must be present in the prices.",
                    "input": prices_schema,
                }
            )

        return prices, existing_prices, added_prices, errors

    def build_price(
        self,
        price_schema: ProductPriceCreate,
        product: Product | None,
        source: ProductPriceSource,
    ) -> ProductPrice:
        model_class = price_schema.get_model_class()
        if isinstance(
            price_schema,
            ProductPriceUnitBasedCreate
            | ProductPriceMeteredTiersCreate
            | ProductPriceSeatBasedCreate,
        ):
            price = model_class(
                product=product,
                source=source,
                **price_schema.model_dump(exclude={"tiers"}),
                tiers=price_schema.tiers.to_tiers(),
            )
        else:
            price = model_class(
                product=product, source=source, **price_schema.model_dump()
            )
        return price

    def validate_price_structure(
        self,
        prices_per_currency: Mapping[str, Sequence[tuple[ProductPrice, int]]],
        prices_schema: object,
        error_prefix: tuple[str, ...],
    ) -> builtins.list[ValidationError]:
        errors: list[ValidationError] = []
        # Track price structure per currency for cross-currency validation
        price_structure_per_currency: dict[str, tuple[bool, bool, bool, bool, int]] = {}

        for currency, currency_prices in prices_per_currency.items():
            # Classify the static prices in this currency. A product may compose
            # one fixed price with one seat-based price (billed `fixed + seat_charge`),
            # plus any number of metered prices. Custom prices stand alone.
            static_prices = [p for p, _ in currency_prices if is_static_price(p)]
            fixed_prices = [p for p in static_prices if is_fixed_price(p)]
            custom_prices = [p for p in static_prices if is_custom_price(p)]
            seat_prices = [p for p in static_prices if is_seat_price(p)]
            unit_prices = [p for p in static_prices if is_unit_price(p)]

            if len(fixed_prices) > 1:
                errors.append(
                    {
                        "type": "value_error",
                        "loc": error_prefix,
                        "msg": "Only one fixed price is allowed.",
                        "input": prices_schema,
                    }
                )
            if len(seat_prices) > 1:
                errors.append(
                    {
                        "type": "value_error",
                        "loc": error_prefix,
                        "msg": "Only one seat-based price is allowed.",
                        "input": prices_schema,
                    }
                )
            if len(custom_prices) > 1:
                errors.append(
                    {
                        "type": "value_error",
                        "loc": error_prefix,
                        "msg": "Only one custom price is allowed.",
                        "input": prices_schema,
                    }
                )
            if len(unit_prices) > 1:
                errors.append(
                    {
                        "type": "value_error",
                        "loc": error_prefix,
                        "msg": "Only one unit-based price is allowed.",
                        "input": prices_schema,
                    }
                )
            if seat_prices and unit_prices:
                errors.append(
                    {
                        "type": "value_error",
                        "loc": error_prefix,
                        "msg": (
                            "A seat-based price cannot be combined with "
                            "a unit-based price."
                        ),
                        "input": prices_schema,
                    }
                )
            if custom_prices and (fixed_prices or seat_prices or unit_prices):
                errors.append(
                    {
                        "type": "value_error",
                        "loc": error_prefix,
                        "msg": (
                            "A custom price cannot be combined with "
                            "a fixed, seat-based or unit-based price."
                        ),
                        "input": prices_schema,
                    }
                )

            # Check that a meter, in any version, appears only once per currency
            currency_meters: set[uuid.UUID | str] = set()
            for metered_price, index in (
                (p, i) for p, i in currency_prices if is_metered_price(p)
            ):
                # Versions of a meter share its external ID. Compare the meter ID when
                # there is none, or when config validates a file: no meter is loaded.
                meter = metered_price.meter
                meter_key = (meter and meter.external_id) or metered_price.meter_id
                if meter_key in currency_meters:
                    errors.append(
                        {
                            "type": "value_error",
                            "loc": (*error_prefix, index, "meter_id"),
                            "msg": "Meter is already used for another price.",
                            "input": metered_price.meter_id,
                        }
                    )
                    continue
                currency_meters.add(meter_key)

            # Check that all prices in the same currency have the same tax_behavior
            tax_behaviors = {p.tax_behavior for p, _ in currency_prices}
            if len(tax_behaviors) > 1:
                errors.append(
                    {
                        "type": "value_error",
                        "loc": error_prefix,
                        "msg": "All prices for the same currency must have the same tax behavior.",
                        "input": prices_schema,
                    }
                )

            # Record the structure:
            # (has_fixed, has_seat, has_unit, has_custom, metered_count)
            price_structure_per_currency[currency] = (
                len(fixed_prices) > 0,
                len(seat_prices) > 0,
                len(unit_prices) > 0,
                len(custom_prices) > 0,
                len(currency_meters),
            )

        # Check that all currencies have the same price structure
        unique_structures = set(price_structure_per_currency.values())
        if len(unique_structures) > 1:
            errors.append(
                {
                    "type": "value_error",
                    "loc": error_prefix,
                    "msg": (
                        "All price currencies must define the same set of price types."
                    ),
                    "input": prices_schema,
                }
            )

        return errors

    async def _archive(self, session: AsyncSession, product: Product) -> Product:
        product.is_archived = True

        checkout_link_repository = CheckoutLinkRepository.from_session(session)
        await checkout_link_repository.archive_product(product.id)

        return product

    async def _unarchive(self, product: Product) -> Product:
        product.is_archived = False
        return product

    async def notify_created(self, session: AsyncSession, product: Product) -> None:
        await self._send_webhook(session, product, WebhookEventType.product_created)
        self._enqueue_organization_review(product)

    async def notify_updated(self, session: AsyncSession, product: Product) -> None:
        await self._send_webhook(session, product, WebhookEventType.product_updated)

    async def notify_retired(self, session: AsyncSession, product: Product) -> None:
        """Send `product.updated` for a version that stopped being current,
        loaded however its caller loaded it."""
        repository = ProductRepository.from_session(session)
        retired = await repository.get_by_id(
            product.id,
            options=(undefer(Product.is_deletable), *repository.get_eager_options()),
        )
        assert retired is not None
        await self.notify_updated(session, retired)

    def _enqueue_organization_review(self, product: Product) -> None:
        """Re-review an active organization when one of its products changes.

        Creating or meaningfully editing a product can change the merchant's
        risk profile, so we re-run the review agent. It is debounced
        per-organization and only pulls the org back into review on a bad
        verdict (see organization_review.tasks). Non-active orgs (e.g. still
        onboarding) are skipped — there is nothing to pull back into review.
        The task also skips orgs below the first-review revenue bar, so
        merchants still experimenting with products don't generate review noise.
        """
        if product.organization.status == OrganizationStatus.ACTIVE:
            enqueue_job(
                "organization_review.run_agent",
                organization_id=product.organization_id,
                context=ReviewContext.PRODUCT_CHANGED,
            )

    async def _send_webhook(
        self,
        session: AsyncSession,
        product: Product,
        event_type: Literal[
            WebhookEventType.product_created, WebhookEventType.product_updated
        ],
    ) -> None:
        organization_repository = OrganizationRepository.from_session(session)
        organization = await organization_repository.get_by_id(product.organization_id)
        if organization is not None:
            await webhook_service.send(session, organization, event_type, product)


product = ProductService()
