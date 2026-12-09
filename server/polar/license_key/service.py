from collections.abc import Sequence
from datetime import timedelta
from typing import cast
from uuid import UUID

import structlog
from pydantic import MISSING
from sqlalchemy import Select, func, inspect, select
from sqlalchemy.orm import joinedload
from sqlalchemy.orm.attributes import set_committed_value

from polar.auth.models import AuthSubject, Customer, Member
from polar.auth.permission import OrganizationPermission
from polar.authz.service import get_accessible_org_ids
from polar.benefit.grant.repository import BenefitGrantRepository
from polar.benefit.strategies import BenefitGrantProperties
from polar.benefit.strategies.license_keys.properties import (
    BenefitLicenseKeyExpirationProperties,
    BenefitLicenseKeysProperties,
)
from polar.exceptions import BadRequest, NotPermitted, PolarError, ResourceNotFound
from polar.kit.pagination import PaginationParams, paginate
from polar.kit.utils import utc_now
from polar.kit.versioning import is_active_api_version_from
from polar.models import (
    Benefit,
    BenefitGrant,
    LicenseKey,
    LicenseKeyActivation,
    Organization,
    User,
)
from polar.models.license_key import LicenseKeyStatus
from polar.models.webhook_endpoint import WebhookEventType
from polar.postgres import AsyncReadSession, AsyncSession
from polar.version import V2027_01
from polar.webhook.service import webhook as webhook_service
from polar.worker import enqueue_job

from .repository import LicenseKeyRepository
from .schemas import (
    LicenseKeyActivate,
    LicenseKeyCreate,
    LicenseKeyDeactivate,
    LicenseKeyUpdate,
    LicenseKeyValidate,
)

log = structlog.get_logger()

ROTATABLE_STATUSES: frozenset[LicenseKeyStatus] = frozenset(
    {
        LicenseKeyStatus.granted,
        LicenseKeyStatus.disabled,
    }
)

# Validations are counted at most once per interval per key, so the apps validating
# a key from every process at startup don't each write to its row.
VALIDATION_RECORD_INTERVAL = timedelta(minutes=1)


def _validation_recently_recorded(license_key: LicenseKey) -> bool:
    return (
        license_key.last_validated_at is not None
        and utc_now() - license_key.last_validated_at < VALIDATION_RECORD_INTERVAL
    )


# The subscription or order granting a key is only part of responses from this version.
GRANT_SOURCE_API_VERSION = V2027_01


def _grant_source_in_response() -> bool:
    return is_active_api_version_from(GRANT_SOURCE_API_VERSION)


async def _load_grant_source(session: AsyncSession, license_key: LicenseKey) -> None:
    unloaded = inspect(license_key).unloaded & {"subscription", "order"}
    if not unloaded:
        return
    if _grant_source_in_response():
        await session.refresh(license_key, attribute_names=list(unloaded))
    else:
        for attribute in unloaded:
            set_committed_value(license_key, attribute, None)


class LicenseKeyError(PolarError): ...


class RotateNotPermitted(LicenseKeyError):
    def __init__(self, status: LicenseKeyStatus) -> None:
        self.status = status
        allowed = ", ".join(sorted(s.value for s in ROTATABLE_STATUSES))
        super().__init__(
            "License key cannot be rotated in its current status. "
            f"Current status: {status}. Allowed statuses: {allowed}.",
            400,
        )


class LicenseKeyService:
    async def list(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[User | Organization],
        *,
        pagination: PaginationParams,
        organization_id: Sequence[UUID] | None = None,
        benefit_id: Sequence[UUID] | None = None,
        status: Sequence[LicenseKeyStatus] | None = None,
    ) -> tuple[Sequence[LicenseKey], int]:
        repository = LicenseKeyRepository.from_session(session)
        org_ids = await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.products_read
        )
        statement = (
            repository.get_statement_by_org_ids(org_ids)
            .order_by(LicenseKey.created_at.asc())
            .options(*repository.get_eager_options())
        )

        if organization_id is not None:
            statement = statement.where(LicenseKey.organization_id.in_(organization_id))

        if benefit_id is not None:
            statement = statement.where(LicenseKey.benefit_id.in_(benefit_id))

        if status is not None:
            statement = statement.where(LicenseKey.status.in_(status))

        return await repository.paginate(
            statement, limit=pagination.limit, page=pagination.page
        )

    async def get(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[User | Organization],
        id: UUID,
    ) -> LicenseKey | None:
        repository = LicenseKeyRepository.from_session(session)
        org_ids = await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.products_read
        )
        statement = (
            repository.get_statement_by_org_ids(org_ids)
            .where(LicenseKey.id == id)
            .options(*repository.get_eager_options())
        )
        return await repository.get_one_or_none(statement)

    async def get_or_raise_by_key(
        self,
        session: AsyncSession,
        *,
        organization_id: UUID,
        key: str,
    ) -> LicenseKey:
        repository = LicenseKeyRepository.from_session(session)
        lk = await repository.get_by_organization_and_key(
            organization_id,
            key,
            options=repository.get_validation_options(
                grant_source=_grant_source_in_response()
            ),
        )
        if lk is None:
            raise ResourceNotFound()
        return lk

    async def get_by_grant_or_raise(
        self,
        session: AsyncSession,
        *,
        id: UUID,
        organization_id: UUID,
        customer_id: UUID,
    ) -> LicenseKey:
        repository = LicenseKeyRepository.from_session(session)
        lk = await repository.get_by_id_organization_and_customer(
            id,
            organization_id,
            customer_id,
            options=repository.get_eager_options(),
        )
        if lk is None:
            raise ResourceNotFound()
        return lk

    async def get_activation_or_raise(
        self, session: AsyncReadSession, *, license_key: LicenseKey, activation_id: UUID
    ) -> LicenseKeyActivation:
        query = select(LicenseKeyActivation).where(
            LicenseKeyActivation.id == activation_id,
            LicenseKeyActivation.license_key_id == license_key.id,
            ~LicenseKeyActivation.is_deleted,
        )
        result = await session.execute(query)
        record = result.scalar_one_or_none()
        if not record:
            raise ResourceNotFound()

        record.license_key = license_key
        return record

    async def update(
        self,
        session: AsyncSession,
        *,
        license_key: LicenseKey,
        updates: LicenseKeyUpdate,
    ) -> LicenseKey:
        update_dict = updates.model_dump(exclude_unset=True)

        status = update_dict.get("status")
        if status == LicenseKeyStatus.granted:
            grant = await self._get_grant(session, license_key, for_update=True)
            if grant is not None and grant.manually_revoked_at is not None:
                raise NotPermitted(
                    "Cannot reactivate a license key for a manually revoked benefit grant."
                )
        if status is not None and status != license_key.status:
            await self._enqueue_grant_lifecycle(session, license_key, status)

        for key, value in update_dict.items():
            setattr(license_key, key, value)

        session.add(license_key)
        await session.flush()

        if update_dict:
            grant = await self._get_grant(session, license_key)
            if grant is not None:
                await self._send_grant_updated_webhook(session, grant, grant.properties)

        return license_key

    async def rotate(
        self,
        session: AsyncSession,
        *,
        license_key: LicenseKey,
    ) -> LicenseKey:
        await session.refresh(
            license_key, attribute_names=["status"], with_for_update=True
        )
        if license_key.status not in ROTATABLE_STATUSES:
            raise RotateNotPermitted(license_key.status)

        await session.refresh(license_key, attribute_names=["benefit"])
        prefix = cast(BenefitLicenseKeysProperties, license_key.benefit.properties).get(
            "prefix"
        )
        grant = await self._get_grant(session, license_key)

        old_key = license_key.key
        license_key.key = LicenseKeyCreate.generate_key(prefix=prefix)
        session.add(license_key)
        await session.flush()

        if grant is not None:
            previous_grant_properties = grant.properties
            grant.properties = {
                **grant.properties,
                "display_key": license_key.display_key,
            }
            session.add(grant)
            await session.flush()
            await self._send_grant_updated_webhook(
                session, grant, previous_grant_properties
            )

        log.info(
            "license_key.rotate",
            license_key_id=license_key.id,
            organization_id=license_key.organization_id,
            customer_id=license_key.customer_id,
            benefit_id=license_key.benefit_id,
            previous_key_suffix=old_key[-6:],
        )
        return license_key

    async def _send_grant_updated_webhook(
        self,
        session: AsyncSession,
        grant: BenefitGrant,
        previous_grant_properties: BenefitGrantProperties,
    ) -> None:
        grant_repository = BenefitGrantRepository.from_session(session)
        loaded = await grant_repository.get_by_id(
            grant.id, options=grant_repository.get_eager_options()
        )
        assert loaded is not None
        loaded.previous_properties = previous_grant_properties
        await webhook_service.send(
            session,
            loaded.benefit.organization,
            WebhookEventType.benefit_grant_updated,
            loaded,
        )
        enqueue_job("customer.state_changed", loaded.customer_id)

    async def _get_grant(
        self,
        session: AsyncSession,
        license_key: LicenseKey,
        *,
        for_update: bool = False,
    ) -> BenefitGrant | None:
        grant_repository = BenefitGrantRepository.from_session(session)
        return await grant_repository.get_by_property_and_organization(
            license_key.organization_id,
            "license_key_id",
            str(license_key.id),
            benefit_id=license_key.benefit_id,
            customer_id=license_key.customer_id,
            for_update=for_update,
        )

    async def _enqueue_grant_lifecycle(
        self,
        session: AsyncSession,
        license_key: LicenseKey,
        status: LicenseKeyStatus,
    ) -> None:
        grant = await self._get_grant(session, license_key)
        if grant is None:
            return

        revoke = status == LicenseKeyStatus.revoked
        already_applied = grant.is_revoked if revoke else grant.is_granted
        if already_applied:
            return

        enqueue_job("license_key.sync_benefit_grant", license_key_id=license_key.id)

    async def validate(
        self,
        session: AsyncSession,
        *,
        license_key: LicenseKey,
        validate: LicenseKeyValidate,
    ) -> LicenseKey:
        bound_logger = log.bind(
            license_key_id=license_key.id,
            organization_id=license_key.organization_id,
            customer_id=license_key.customer_id,
            benefit_id=license_key.benefit_id,
        )
        increment_usage = (
            validate.increment_usage if validate.increment_usage is not MISSING else 0
        )
        if increment_usage:
            await session.refresh(
                license_key,
                attribute_names=[
                    "status",
                    "expires_at",
                    "usage",
                    "limit_usage",
                    "validations",
                ],
                with_for_update=True,
            )
        if not license_key.is_active():
            bound_logger.info("license_key.validate.invalid_status")
            raise ResourceNotFound("License key is no longer active.")

        if license_key.expires_at and utc_now() >= license_key.expires_at:
            bound_logger.info("license_key.validate.invalid_ttl")
            raise ResourceNotFound("License key has expired.")

        if validate.activation_id is not MISSING:
            activation = await self.get_activation_or_raise(
                session,
                license_key=license_key,
                activation_id=validate.activation_id,
            )
            if activation.conditions and validate.conditions != activation.conditions:
                # Skip logging UGC conditions
                bound_logger.info("license_key.validate.invalid_conditions")
                raise ResourceNotFound("License key does not match required conditions")
            license_key.activation = activation

        if (
            validate.benefit_id is not MISSING
            and validate.benefit_id != license_key.benefit_id
        ):
            bound_logger.info("license_key.validate.invalid_benefit")
            raise ResourceNotFound("License key does not match given benefit.")

        if (
            validate.customer_id is not MISSING
            and validate.customer_id != license_key.customer_id
        ):
            bound_logger.warning(
                "license_key.validate.invalid_owner",
                validate_customer_id=validate.customer_id,
            )
            raise ResourceNotFound("License key does not match given user.")

        if (
            validate.external_benefit_id is not MISSING
            and validate.external_benefit_id != license_key.benefit.external_id
        ):
            bound_logger.info("license_key.validate.invalid_benefit")
            raise ResourceNotFound("License key does not match given benefit.")

        if (
            validate.external_customer_id is not MISSING
            and validate.external_customer_id != license_key.customer.external_id
        ):
            bound_logger.warning("license_key.validate.invalid_owner")
            raise ResourceNotFound("License key does not match given user.")

        if increment_usage and license_key.limit_usage:
            remaining = license_key.limit_usage - license_key.usage
            if increment_usage > remaining:
                bound_logger.info(
                    "license_key.validate.insufficient_usage",
                    usage_remaining=remaining,
                    usage_requested=increment_usage,
                )
                raise BadRequest(f"License key only has {remaining} more usages.")

        await _load_grant_source(session, license_key)
        if increment_usage:
            license_key.mark_validated(increment_usage=increment_usage)
            session.add(license_key)
        elif not _validation_recently_recorded(license_key):
            repository = LicenseKeyRepository.from_session(session)
            if not await repository.record_validation(license_key):
                bound_logger.info("license_key.validate.invalid_status")
                raise ResourceNotFound("License key is no longer active.")
        bound_logger.info("license_key.validate")
        return license_key

    async def get_activation_count(
        self,
        session: AsyncSession,
        license_key: LicenseKey,
    ) -> int:
        query = select(func.count(LicenseKeyActivation.id)).where(
            LicenseKeyActivation.license_key_id == license_key.id,
            ~LicenseKeyActivation.is_deleted,
        )
        res = await session.execute(query)
        count = res.scalar()
        if count:
            return count
        return 0

    async def activate(
        self,
        session: AsyncSession,
        license_key: LicenseKey,
        activate: LicenseKeyActivate,
    ) -> LicenseKeyActivation:
        await session.refresh(
            license_key,
            attribute_names=["status", "expires_at", "limit_activations", "deleted_at"],
            with_for_update=True,
        )

        if license_key.deleted_at is not None:
            raise ResourceNotFound()

        if not license_key.is_active():
            raise NotPermitted(
                "License key is no longer active. "
                "This license key can not be activated."
            )

        if license_key.expires_at and utc_now() >= license_key.expires_at:
            raise NotPermitted("License key has expired.")

        if not license_key.limit_activations:
            raise NotPermitted(
                "This license key does not support activations. "
                "Use the /validate endpoint instead to check license validity."
            )

        current_activation_count = await self.get_activation_count(
            session,
            license_key=license_key,
        )
        if current_activation_count >= license_key.limit_activations:
            log.info(
                "license_key.activate.limit_reached",
                license_key_id=license_key.id,
                organization_id=license_key.organization_id,
                customer_id=license_key.customer_id,
                benefit_id=license_key.benefit_id,
            )
            raise NotPermitted("License key activation limit already reached")

        await _load_grant_source(session, license_key)
        instance = LicenseKeyActivation(
            license_key=license_key,
            label=activate.label,
            conditions=activate.conditions,
            meta=activate.meta,
        )
        session.add(instance)
        await session.flush()
        assert instance.id
        log.info(
            "license_key.activate",
            license_key_id=license_key.id,
            organization_id=license_key.organization_id,
            customer_id=license_key.customer_id,
            benefit_id=license_key.benefit_id,
            activation_id=instance.id,
        )
        return instance

    async def deactivate(
        self,
        session: AsyncSession,
        license_key: LicenseKey,
        deactivate: LicenseKeyDeactivate,
    ) -> bool:
        activation = await self.get_activation_or_raise(
            session,
            license_key=license_key,
            activation_id=deactivate.activation_id,
        )
        activation.mark_deleted()
        session.add(activation)
        await session.flush()
        assert activation.is_deleted
        log.info(
            "license_key.deactivate",
            license_key_id=license_key.id,
            organization_id=license_key.organization_id,
            customer_id=license_key.customer_id,
            benefit_id=license_key.benefit_id,
            activation_id=activation.id,
        )
        return True

    async def customer_grant(
        self,
        session: AsyncSession,
        *,
        customer: Customer,
        benefit: Benefit,
        license_key_id: UUID | None = None,
        key: str | None = None,
        member_id: UUID | None = None,
        set_expiration: bool = True,
        regrant: bool = False,
    ) -> LicenseKey:
        props = cast(BenefitLicenseKeysProperties, benefit.properties)
        expires = props.get("expires", None) if set_expiration else None
        if key is not None:
            create_schema = LicenseKeyCreate.build(
                organization_id=benefit.organization_id,
                customer_id=customer.id,
                benefit_id=benefit.id,
                key=key,
                limit_usage=props.get("limit_usage", None),
                activations=props.get("activations", None),
                expires=expires,
            )
        else:
            create_schema = LicenseKeyCreate.build(
                organization_id=benefit.organization_id,
                customer_id=customer.id,
                benefit_id=benefit.id,
                prefix=props.get("prefix", None),
                limit_usage=props.get("limit_usage", None),
                activations=props.get("activations", None),
                expires=expires,
            )

        log.info(
            "license_key.grant.request",
            organization_id=benefit.organization_id,
            customer_id=customer.id,
            benefit_id=benefit.id,
        )
        if license_key_id:
            return await self.customer_update_grant(
                session,
                create_schema=create_schema,
                license_key_id=license_key_id,
                expires=expires,
                member_id=member_id,
                regrant=regrant,
                properties=props,
            )

        return await self.customer_create_grant(
            session,
            create_schema=create_schema,
            member_id=member_id,
        )

    async def customer_update_grant(
        self,
        session: AsyncSession,
        *,
        license_key_id: UUID,
        create_schema: LicenseKeyCreate,
        properties: BenefitLicenseKeysProperties,
        expires: BenefitLicenseKeyExpirationProperties | None = None,
        member_id: UUID | None = None,
        regrant: bool = False,
    ) -> LicenseKey:
        key = await self.get_by_grant_or_raise(
            session,
            id=license_key_id,
            organization_id=create_schema.organization_id,
            customer_id=create_schema.customer_id,
        )

        if regrant and key.status == LicenseKeyStatus.revoked:
            key.mark_granted()

        if member_id is not None and key.member_id is None:
            key.member_id = member_id

        if not regrant and expires and create_schema.expires_at is not None:
            create_schema.expires_at = LicenseKeyCreate.generate_expiration_dt(
                expires["ttl"], expires["timeframe"], start=key.created_at
            )

        update_attrs = [
            "benefit_id",
            "expires_at",
            "limit_activations",
            "limit_usage",
        ]
        previous = cast(BenefitLicenseKeysProperties, key.benefit.properties)
        if key.benefit_id != create_schema.benefit_id and all(
            previous.get(name) == properties.get(name)
            for name in ("expires", "activations", "limit_usage")
        ):
            update_attrs = ["benefit_id"]
        for attr in update_attrs:
            current = getattr(key, attr)
            updated = getattr(create_schema, attr)
            if current != updated:
                setattr(key, attr, updated)

        session.add(key)
        await session.flush()
        assert key.id is not None
        log.info(
            "license_key.grant.update",
            license_key_id=key.id,
            organization_id=key.organization_id,
            customer_id=key.customer_id,
            benefit_id=key.benefit_id,
        )
        return key

    async def customer_create_grant(
        self,
        session: AsyncSession,
        *,
        create_schema: LicenseKeyCreate,
        member_id: UUID | None = None,
    ) -> LicenseKey:
        key = LicenseKey(**create_schema.model_dump())
        key.member_id = member_id
        session.add(key)
        await session.flush()
        assert key.id is not None
        log.info(
            "license_key.grant.create",
            license_key_id=key.id,
            organization_id=key.organization_id,
            customer_id=key.customer_id,
            benefit_id=key.benefit_id,
        )
        return key

    async def customer_revoke(
        self,
        session: AsyncSession,
        customer: Customer,
        benefit: Benefit,
        license_key_id: UUID,
    ) -> LicenseKey:
        key = await self.get_by_grant_or_raise(
            session,
            id=license_key_id,
            organization_id=benefit.organization_id,
            customer_id=customer.id,
        )
        key.mark_revoked()
        session.add(key)
        await session.flush()
        log.info(
            "license_key.revoke",
            license_key_id=key.id,
            organization_id=key.organization_id,
            customer_id=key.customer_id,
            benefit_id=key.benefit_id,
        )
        return key

    async def get_customer_list(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Customer | Member],
        *,
        pagination: PaginationParams,
        benefit_id: UUID | None = None,
    ) -> tuple[Sequence[LicenseKey], int]:
        query = (
            self._get_select_customer_base(session, auth_subject)
            .order_by(LicenseKey.created_at.asc())
            .options(
                joinedload(LicenseKey.benefit),
            )
        )

        if benefit_id:
            query = query.where(LicenseKey.benefit_id == benefit_id)

        return await paginate(session, query, pagination=pagination)

    async def get_customer_license_key(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Customer | Member],
        license_key_id: UUID,
    ) -> LicenseKey | None:
        query = (
            self._get_select_customer_base(session, auth_subject)
            .where(LicenseKey.id == license_key_id)
            .options(joinedload(LicenseKey.activations), joinedload(LicenseKey.benefit))
        )
        result = await session.execute(query)
        return result.unique().scalar_one_or_none()

    def _get_select_customer_base(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Customer | Member],
    ) -> Select[LicenseKey]:
        repository = LicenseKeyRepository.from_session(session)
        return repository.get_customer_statement(auth_subject).options(
            joinedload(LicenseKey.customer), joinedload(LicenseKey.member)
        )


license_key = LicenseKeyService()
