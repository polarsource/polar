import uuid
from collections.abc import Sequence
from typing import Any

from pydantic import MISSING
from sqlalchemy import (
    Select,
    UnaryExpression,
    asc,
    delete,
    desc,
    func,
    or_,
    select,
    update,
)
from sqlalchemy.orm import contains_eager
from sqlalchemy.sql.elements import OrderByList

from polar.auth.models import (
    Agent,
    AuthSubject,
    is_agent,
    is_organization,
    is_platform,
    is_user,
)
from polar.auth.permission import OrganizationPermission
from polar.authz.repository import select_accessible_org_ids
from polar.authz.service import (
    assert_organization_permission,
    assert_resource_permission,
)
from polar.catalog.copy import omitted_columns
from polar.catalog.repository import CatalogRepository
from polar.catalog.service import catalog as catalog_service
from polar.custom_field.sorting import CustomFieldSortProperty
from polar.declarative_config.guard import assert_catalog_editable
from polar.exceptions import PolarError, PolarRequestValidationError
from polar.kit.pagination import PaginationParams, paginate
from polar.kit.services import ResourceServiceReader
from polar.kit.sorting import Sorting
from polar.models import CustomField, Organization, Platform, User
from polar.models.catalog import CatalogStatus
from polar.models.custom_field import CustomFieldType
from polar.organization.resolver import get_payload_organization
from polar.postgres import AsyncReadSession, AsyncSession

from .attachment import attached_custom_fields_models
from .data import custom_field_data_models
from .repository import CustomFieldRepository
from .schemas import CustomFieldCreate, CustomFieldUpdate


class CustomFieldVersionLocked(PolarError):
    def __init__(self) -> None:
        super().__init__(
            "This custom field has other versions. Only its current version "
            "can be updated or deleted, and its slug can't change.",
            409,
        )


class CustomFieldService(ResourceServiceReader[CustomField]):
    async def list(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        *,
        organization_id: Sequence[uuid.UUID] | None = None,
        query: str | None = None,
        type: Sequence[CustomFieldType] | None = None,
        catalog_id: Sequence[uuid.UUID] | None = None,
        catalog_status: Sequence[CatalogStatus] | None = None,
        pagination: PaginationParams,
        sorting: Sequence[Sorting[CustomFieldSortProperty]] = (
            (CustomFieldSortProperty.slug, False),
        ),
    ) -> tuple[Sequence[CustomField], int]:
        statement = self._get_readable_custom_field_statement(auth_subject)

        if organization_id is not None:
            statement = statement.where(
                CustomField.organization_id.in_(organization_id)
            )

        if query is not None:
            statement = statement.where(
                or_(
                    CustomField.name.ilike(f"%{query}%"),
                    CustomField.slug.ilike(f"%{query}%"),
                )
            )

        if type is not None:
            statement = statement.where(CustomField.type.in_(type))

        if catalog_id is not None or catalog_status is not None:
            statement = CustomFieldRepository.from_session(
                session
            ).apply_catalog_filter(statement, catalog_id, catalog_status)

        order_by_clauses: list[OrderByList | UnaryExpression[Any]] = []
        for criterion, is_desc in sorting:
            clause_function = desc if is_desc else asc
            if criterion == CustomFieldSortProperty.created_at:
                order_by_clauses.append(clause_function(CustomField.created_at))
            elif criterion == CustomFieldSortProperty.slug:
                order_by_clauses.append(clause_function(CustomField.slug))
            elif criterion == CustomFieldSortProperty.custom_field_name:
                order_by_clauses.append(clause_function(CustomField.name))
            elif criterion == CustomFieldSortProperty.type:
                order_by_clauses.append(clause_function(CustomField.type))
        statement = statement.order_by(*order_by_clauses)

        return await paginate(session, statement, pagination=pagination)

    async def get_by_id(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        id: uuid.UUID,
    ) -> CustomField | None:
        statement = self._get_readable_custom_field_statement(auth_subject).where(
            CustomField.id == id
        )
        result = await session.execute(statement)
        return result.scalar_one_or_none()

    async def create(
        self,
        session: AsyncSession,
        custom_field_create: CustomFieldCreate,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
    ) -> CustomField:
        organization = await get_payload_organization(
            session, auth_subject, custom_field_create
        )
        await assert_organization_permission(
            session,
            auth_subject,
            organization.id,
            OrganizationPermission.custom_fields_manage,
        )
        await assert_catalog_editable(session, organization.id)
        in_draft = organization.is_catalog_versioning_enabled

        if in_draft:
            await CatalogRepository.from_session(session).lock(organization.id)

            await catalog_service.assert_no_draft_version(
                session, organization, CustomField, custom_field_create.slug
            )

        repository = CustomFieldRepository.from_session(session)
        live = await repository.get_by_organization_and_slug(
            organization.id, custom_field_create.slug
        )
        if live is not None and not in_draft:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "slug"),
                        "msg": "Custom field with this slug already exists.",
                        "input": custom_field_create.slug,
                    }
                ]
            )

        inherited: dict[str, Any] = {}
        if live is not None:
            if live.type != custom_field_create.type:
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "value_error",
                            "loc": ("body", "type"),
                            "msg": "The type of an existing custom field can't be "
                            "changed.",
                            "input": custom_field_create.type,
                        }
                    ]
                )
            inherited = omitted_columns(
                live, custom_field_create, exclude={"organization_id"}
            )

        custom_field = CustomField(
            **{
                **custom_field_create.model_dump(
                    exclude={"organization_id"}, by_alias=True
                ),
                **inherited,
            },
            organization=organization,
            is_current=not in_draft,
        )
        session.add(custom_field)
        if in_draft:
            await session.flush()
            await catalog_service.add_to_draft(session, organization, custom_field)

        return custom_field

    async def update(
        self,
        session: AsyncSession,
        custom_field: CustomField,
        custom_field_update: CustomFieldUpdate,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
    ) -> CustomField:
        await assert_resource_permission(
            session,
            auth_subject,
            custom_field,
            OrganizationPermission.custom_fields_manage,
        )
        await assert_catalog_editable(session, custom_field.organization_id)
        organization = custom_field.organization
        in_draft = organization.is_catalog_versioning_enabled
        repository = CustomFieldRepository.from_session(session)
        slug_changed = (
            custom_field_update.slug is not MISSING
            and custom_field.slug != custom_field_update.slug
        )
        if in_draft:
            if slug_changed:
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "value_error",
                            "loc": ("body", "slug"),
                            "msg": "The slug of a custom field can't be changed "
                            "when catalog versioning is enabled.",
                            "input": custom_field_update.slug,
                        }
                    ]
                )
            await catalog_service.assert_draft_version(
                session, organization, custom_field
            )
        elif not custom_field.is_current or (
            slug_changed and await repository.has_versions(custom_field)
        ):
            raise CustomFieldVersionLocked()

        if custom_field.type != custom_field_update.type:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "type"),
                        "msg": "The type of a custom field can't be changed.",
                        "input": custom_field_update.type,
                    }
                ]
            )

        if (
            custom_field_update.slug is not MISSING
            and custom_field.slug != custom_field_update.slug
        ):
            existing_field = await repository.get_by_organization_and_slug(
                custom_field.organization_id, custom_field_update.slug
            )
            if existing_field is not None and existing_field.id != custom_field.id:
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "value_error",
                            "loc": ("body", "slug"),
                            "msg": "Custom field with this slug already exists.",
                            "input": custom_field_update.slug,
                        }
                    ]
                )

        previous_slug = custom_field.slug
        for attr, value in custom_field_update.model_dump(
            exclude_unset=True, by_alias=True
        ).items():
            setattr(custom_field, attr, value)

        # Update the slug from all custom_field_data JSONB
        if previous_slug != custom_field.slug:
            for model in custom_field_data_models:
                update_statement = (
                    update(model)
                    .where(
                        model.organization == custom_field.organization,
                        model.custom_field_data.has_key(previous_slug),
                    )
                    .values(
                        custom_field_data=(
                            model.custom_field_data.op("-")(previous_slug)
                        ).op("||")(
                            func.jsonb_build_object(
                                custom_field.slug,
                                model.custom_field_data[previous_slug],
                            )
                        )
                    )
                )
                await session.execute(update_statement)

        session.add(custom_field)
        return custom_field

    async def delete(
        self,
        session: AsyncSession,
        custom_field: CustomField,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
    ) -> CustomField:
        await assert_resource_permission(
            session,
            auth_subject,
            custom_field,
            OrganizationPermission.custom_fields_manage,
        )
        await assert_catalog_editable(session, custom_field.organization_id)
        organization = custom_field.organization
        if organization.is_catalog_versioning_enabled:
            await catalog_service.remove_from_draft(session, organization, custom_field)
            return custom_field
        if not custom_field.is_current:
            raise CustomFieldVersionLocked()
        custom_field.set_deleted_at()
        session.add(custom_field)

        # Delete row with this custom field from all association tables
        for model in attached_custom_fields_models:
            delete_statement = delete(model).where(
                model.custom_field_id == custom_field.id
            )
            await session.execute(delete_statement)

        return custom_field

    async def get_by_organization_and_id(
        self, session: AsyncSession, id: uuid.UUID, organization_id: uuid.UUID
    ) -> CustomField | None:
        statement = select(CustomField).where(
            ~CustomField.is_deleted,
            CustomField.organization_id == organization_id,
            CustomField.id == id,
        )
        result = await session.execute(statement)
        return result.scalar_one_or_none()

    def _get_readable_custom_field_statement(
        self, auth_subject: AuthSubject[Platform | User | Organization | Agent]
    ) -> Select[CustomField]:
        statement = (
            select(CustomField)
            .where(~CustomField.is_deleted)
            .join(Organization, Organization.id == CustomField.organization_id)
            .options(contains_eager(CustomField.organization))
        )

        if is_platform(auth_subject) or is_user(auth_subject) or is_agent(auth_subject):
            statement = statement.where(
                CustomField.organization_id.in_(
                    select_accessible_org_ids(
                        auth_subject,
                        permission=OrganizationPermission.custom_fields_read,
                    )
                )
            )
        elif is_organization(auth_subject):
            statement = statement.where(
                CustomField.organization_id == auth_subject.subject.id,
            )

        return statement


custom_field = CustomFieldService(CustomField)
