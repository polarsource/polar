import contextlib
import uuid
from collections.abc import Sequence
from typing import Any

from pydantic import MISSING, BaseModel
from sqlalchemy import case, delete
from sqlalchemy.exc import MultipleResultsFound

from polar.auth.models import Agent, AuthSubject
from polar.auth.permission import OrganizationPermission
from polar.authz.service import (
    assert_organization_permission,
    assert_resource_permission,
    get_accessible_org_ids,
)
from polar.catalog.copy import omitted_columns
from polar.catalog.repository import CatalogRepository
from polar.catalog.service import catalog as catalog_service
from polar.declarative_config.guard import (
    DeclarativeConfigManaged,
    assert_catalog_editable,
)
from polar.exceptions import NotPermitted, PolarError, PolarRequestValidationError
from polar.kit.db.postgres import AsyncReadSession, AsyncSession
from polar.kit.external_id import require_external_id
from polar.kit.metadata import MetadataQuery, apply_metadata_clause
from polar.kit.pagination import PaginationParams
from polar.kit.sorting import Sorting
from polar.kit.versioning import all_api_versions
from polar.kit.visibility import Visibility
from polar.models import Benefit, Organization, Platform, ProductBenefit, User
from polar.models.benefit import BenefitType
from polar.models.catalog import CatalogStatus
from polar.models.webhook_endpoint import WebhookEventType
from polar.organization.resolver import get_payload_organization
from polar.outpost.stream import enqueue as enqueue_outpost_event
from polar.redis import Redis
from polar.webhook.service import webhook as webhook_service
from polar.worker import enqueue_job

from .grant.service import benefit_grant as benefit_grant_service
from .registry import get_benefit_strategy
from .repository import BenefitRepository
from .schemas import BenefitCreate, BenefitUpdate
from .sorting import BenefitSortProperty


class AmbiguousExternalBenefitID(PolarError):
    def __init__(self, external_id: str) -> None:
        self.external_id = external_id
        super().__init__(
            "Several benefits across your organizations share this external ID. "
            "Use an organization-scoped token, the Polar benefit ID, "
            "or a unique external ID to disambiguate.",
            409,
        )


class BenefitService:
    async def list(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        *,
        type: Sequence[BenefitType] | None = None,
        organization_id: Sequence[uuid.UUID] | None = None,
        id_in: Sequence[uuid.UUID] | None = None,
        id_not_in: Sequence[uuid.UUID] | None = None,
        external_id: Sequence[str] | None = None,
        catalog_id: Sequence[uuid.UUID] | None = None,
        catalog_status: Sequence[CatalogStatus] | None = None,
        visibility: Sequence[Visibility] | None = None,
        metadata: MetadataQuery | None = None,
        pagination: PaginationParams,
        sorting: Sequence[Sorting[BenefitSortProperty]] = (
            (BenefitSortProperty.created_at, True),
        ),
        query: str | None = None,
    ) -> tuple[Sequence[Benefit], int]:
        repository = BenefitRepository.from_session(session)
        org_ids = await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.products_read
        )
        statement = repository.get_statement_by_org_ids(org_ids)

        if type is not None:
            statement = statement.where(Benefit.type.in_(type))

        if organization_id is not None:
            statement = statement.where(Benefit.organization_id.in_(organization_id))

        if id_in is not None:
            statement = statement.where(Benefit.id.in_(id_in))

        if catalog_id is not None or catalog_status is not None:
            statement = repository.apply_catalog_filter(
                statement, org_ids, catalog_id, catalog_status
            )

        if id_not_in is not None:
            statement = statement.where(Benefit.id.notin_(id_not_in))

        if external_id is not None:
            statement = statement.where(Benefit.external_id.in_(external_id))

        if query is not None:
            statement = statement.where(Benefit.description.ilike(f"%{query}%"))

        if visibility is not None:
            statement = statement.where(Benefit.visibility.in_(visibility))

        if metadata is not None:
            statement = apply_metadata_clause(Benefit, statement, metadata)

        user_order_sorting = [
            s for s in sorting if s[0] == BenefitSortProperty.user_order
        ]
        other_sorting: list[Sorting[BenefitSortProperty]] = [
            s for s in sorting if s[0] != BenefitSortProperty.user_order
        ]

        if user_order_sorting and id_in:
            order_cases = {benefit_id: idx for idx, benefit_id in enumerate(id_in)}
            case_expression = case(order_cases, value=Benefit.id)
            _, is_desc = user_order_sorting[0]
            if is_desc:
                statement = statement.order_by(case_expression.desc())
            else:
                statement = statement.order_by(case_expression)

        if other_sorting:
            statement = repository.apply_sorting(statement, other_sorting)
        elif not user_order_sorting:
            statement = repository.apply_sorting(statement, sorting)

        return await repository.paginate(
            statement, limit=pagination.limit, page=pagination.page
        )

    async def get(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        id: uuid.UUID,
    ) -> Benefit | None:
        repository = BenefitRepository.from_session(session)
        org_ids = await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.products_read
        )
        statement = (
            repository.get_statement_by_org_ids(org_ids)
            .where(Benefit.id == id)
            .options(*repository.get_eager_options())
        )
        return await repository.get_one_or_none(statement)

    async def get_external(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        external_id: str,
    ) -> Benefit | None:
        repository = BenefitRepository.from_session(session)
        org_ids = await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.products_read
        )
        statement = (
            repository.get_statement_by_org_ids(org_ids)
            .where(Benefit.external_id == external_id, Benefit.is_current)
            .options(*repository.get_eager_options())
        )
        try:
            return await repository.get_one_or_none(statement)
        except MultipleResultsFound as e:
            raise AmbiguousExternalBenefitID(external_id) from e

    async def user_create(
        self,
        session: AsyncSession,
        redis: Redis,
        create_schema: BenefitCreate,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        *,
        notify: bool = True,
        declarative_config: bool = False,
    ) -> Benefit:
        """``notify=False`` skips the ``benefit.created`` webhook, for a benefit
        that isn't final yet."""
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
            create_schema.type == BenefitType.slack_shared_channel
            and not organization.feature_settings.get("slack_benefit_enabled", False)
        ):
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "type"),
                        "msg": "Slack shared channel benefit is not enabled for this organization.",
                        "input": create_schema.type,
                    }
                ]
            )

        repository = BenefitRepository.from_session(session)
        await CatalogRepository.from_session(session).lock(organization.id)
        if (
            await repository.count_by_organization_id(organization.id)
            >= organization.benefits_limit
        ):
            raise NotPermitted(
                f"Organization has reached its limit of {organization.benefits_limit} benefits."
            )

        live: Benefit | None = None
        if create_schema.external_id is not MISSING:
            if in_draft:
                await catalog_service.assert_not_in_draft(
                    session, organization, Benefit, create_schema.external_id
                )
            live = await repository.get_by_external_id_and_organization(
                create_schema.external_id, organization.id
            )
            if live is not None and not in_draft:
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "value_error",
                            "loc": ("body", "external_id"),
                            "msg": "A benefit with this external ID already exists.",
                            "input": create_schema.external_id,
                        }
                    ]
                )

        inherited: dict[str, Any] = {}
        if live is not None:
            if live.type != create_schema.type:
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "value_error",
                            "loc": ("body", "type"),
                            "msg": "The type of an existing benefit can't be changed.",
                            "input": create_schema.type,
                        }
                    ]
                )
            inherited = omitted_columns(live, create_schema)

        try:
            is_tax_applicable = getattr(create_schema, "is_tax_applicable")
        except AttributeError:
            is_tax_applicable = create_schema.type.is_tax_applicable()

        benefit_strategy = get_benefit_strategy(create_schema.type, session, redis)
        with all_api_versions() if declarative_config else contextlib.nullcontext():
            properties_dict = create_schema.properties.model_dump(
                mode="json", by_alias=True
            )
        if live is not None:
            self._keep_omitted_properties(
                live, create_schema.properties, properties_dict
            )
        properties = await benefit_strategy.validate_properties(
            auth_subject, organization, properties_dict
        )
        if (
            not create_schema.type.is_visibility_configurable()
            and create_schema.visibility is not None
            and create_schema.visibility != Visibility.public
        ):
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "visibility"),
                        "msg": (
                            "Visibility is not configurable for this benefit type "
                            "and must be public."
                        ),
                        "input": create_schema.visibility,
                    }
                ]
            )

        visibility = create_schema.type.resolve_visibility(create_schema.visibility)

        benefit = Benefit(
            organization=organization,
            is_current=not in_draft,
            **{
                "is_tax_applicable": is_tax_applicable,
                "properties": properties,
                "visibility": visibility,
                **create_schema.model_dump(
                    by_alias=True,
                    exclude={
                        "organization_id",
                        "is_tax_applicable",
                        "properties",
                        "visibility",
                    },
                ),
                **inherited,
            },
        )
        session.add(benefit)
        await session.flush()
        enqueue_outpost_event(organization.id, {"type": "configuration"})

        if in_draft:
            await catalog_service.add_to_draft(session, organization, benefit)
        elif notify:
            await webhook_service.send(
                session, organization, WebhookEventType.benefit_created, benefit
            )

        return benefit

    async def update(
        self,
        session: AsyncSession,
        redis: Redis,
        benefit: Benefit,
        benefit_update: BenefitUpdate,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        *,
        declarative_config: bool = False,
    ) -> Benefit:
        await assert_resource_permission(
            session, auth_subject, benefit, OrganizationPermission.products_manage
        )
        if not declarative_config:
            await assert_catalog_editable(session, benefit.organization_id)
            if benefit.organization.is_catalog_versioning_enabled:
                await catalog_service.assert_in_draft(
                    session, benefit.organization, benefit
                )

        if benefit_update.type != benefit.type:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "type"),
                        "msg": "Benefit type cannot be changed.",
                        "input": benefit.type,
                    }
                ]
            )

        if (
            benefit_update.external_id is not MISSING
            and benefit_update.external_id != benefit.external_id
        ):
            repository = BenefitRepository.from_session(session)
            if benefit.external_id is not None:
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "value_error",
                            "loc": ("body", "external_id"),
                            "msg": "Benefit external ID cannot be updated.",
                            "input": benefit_update.external_id,
                        }
                    ]
                )
            if await repository.get_by_external_id_and_organization(
                benefit_update.external_id, benefit.organization_id
            ):
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "value_error",
                            "loc": ("body", "external_id"),
                            "msg": "A benefit with this external ID already exists.",
                            "input": benefit_update.external_id,
                        }
                    ]
                )

        update_dict = benefit_update.model_dump(
            by_alias=True, exclude_unset=True, exclude={"type", "properties"}
        )

        if "visibility" in update_dict:
            visibility: Visibility | None = update_dict["visibility"]
            if (
                not benefit.type.is_visibility_configurable()
                and visibility is not None
                and visibility != Visibility.public
            ):
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "value_error",
                            "loc": ("body", "visibility"),
                            "msg": (
                                "Visibility is not configurable for this benefit "
                                "type and must be public."
                            ),
                            "input": visibility,
                        }
                    ]
                )
            update_dict["visibility"] = benefit.type.resolve_visibility(visibility)

        properties_update: BaseModel | MISSING = benefit_update.properties
        if properties_update is not MISSING:
            benefit_strategy = get_benefit_strategy(benefit.type, session, redis)
            with all_api_versions() if declarative_config else contextlib.nullcontext():
                properties = properties_update.model_dump(mode="json", by_alias=True)
            self._keep_omitted_properties(benefit, properties_update, properties)
            update_dict["properties"] = await benefit_strategy.validate_properties(
                auth_subject, benefit.organization, properties
            )

        previous_properties = benefit.properties

        for key, value in update_dict.items():
            setattr(benefit, key, value)
        session.add(benefit)

        await benefit_grant_service.enqueue_benefit_grant_updates(
            session, redis, benefit, previous_properties
        )
        enqueue_outpost_event(benefit.organization_id, {"type": "configuration"})

        if (
            properties_update is not MISSING
            and not declarative_config
            and benefit.organization.is_catalog_versioning_enabled
        ):
            # Swap a credited live meter for the draft's version of it.
            await catalog_service.add_to_draft(session, benefit.organization, benefit)

        await webhook_service.send(
            session,
            benefit.organization,
            WebhookEventType.benefit_updated,
            benefit,
        )

        return benefit

    async def delete(
        self,
        session: AsyncSession,
        benefit: Benefit,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
    ) -> Benefit:
        await assert_resource_permission(
            session, auth_subject, benefit, OrganizationPermission.products_manage
        )
        await assert_catalog_editable(session, benefit.organization_id)

        if not benefit.deletable:
            raise NotPermitted()

        if benefit.organization.is_catalog_versioning_enabled:
            await catalog_service.remove_from_draft(
                session, benefit.organization, benefit
            )
            return benefit

        repository = BenefitRepository.from_session(session)
        await repository.soft_delete(benefit)
        statement = delete(ProductBenefit).where(
            ProductBenefit.benefit_id == benefit.id
        )
        await session.execute(statement)

        enqueue_job("benefit.delete", benefit_id=benefit.id)
        enqueue_outpost_event(benefit.organization_id, {"type": "configuration"})

        await webhook_service.send(
            session, benefit.organization, WebhookEventType.benefit_updated, benefit
        )

        return benefit

    def _keep_omitted_properties(
        self, benefit: Benefit, sent: BaseModel, properties: dict[str, Any]
    ) -> None:
        """Keep the benefit's archived files and proration when a change to it
        doesn't mention them."""
        if (
            benefit.type == BenefitType.downloadables
            and "archived" not in sent.model_fields_set
        ):
            properties["archived"] = benefit.properties.get("archived", {})
        if (
            benefit.type == BenefitType.meter_credit
            and "prorate" not in sent.model_fields_set
        ):
            properties["prorate"] = benefit.properties.get("prorate", False)


benefit = BenefitService()
