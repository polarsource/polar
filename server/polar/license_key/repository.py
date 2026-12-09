from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import Select, or_, select, update
from sqlalchemy.orm import joinedload
from sqlalchemy.orm.attributes import set_committed_value

from polar.auth.models import (
    AuthSubject,
    Customer,
    Member,
    is_member,
)
from polar.authz.types import AccessibleOrganizationID
from polar.kit.repository import (
    Options,
    RepositoryBase,
    RepositorySoftDeletionIDMixin,
    RepositorySoftDeletionMixin,
)
from polar.kit.utils import utc_now
from polar.models import LicenseKey, LicenseKeyActivation, Order, Subscription
from polar.models.license_key import LicenseKeyStatus


class LicenseKeyRepository(
    RepositorySoftDeletionIDMixin[LicenseKey, UUID],
    RepositorySoftDeletionMixin[LicenseKey],
    RepositoryBase[LicenseKey],
):
    model = LicenseKey

    async def record_validation(self, license_key: LicenseKey) -> bool:
        now = utc_now()
        statement = (
            update(LicenseKey)
            .where(
                LicenseKey.id == license_key.id,
                LicenseKey.status == LicenseKeyStatus.granted,
                or_(LicenseKey.expires_at.is_(None), LicenseKey.expires_at > now),
            )
            .values(validations=LicenseKey.validations + 1, last_validated_at=now)
            .returning(
                LicenseKey.validations,
                LicenseKey.last_validated_at,
                LicenseKey.modified_at,
            )
            .execution_options(synchronize_session=False)
        )
        result = await self.session.execute(statement)
        row = result.one_or_none()
        if row is None:
            return False
        for attribute, value in row._mapping.items():
            set_committed_value(license_key, attribute, value)
        return True

    async def get_by_organization_and_key(
        self,
        organization: UUID,
        key: str,
        *,
        include_deleted: bool = False,
        options: Options = (),
    ) -> LicenseKey | None:
        statement = (
            self.get_base_statement(include_deleted=include_deleted)
            .where(LicenseKey.organization_id == organization, LicenseKey.key == key)
            .options(*options)
        )
        return await self.get_one_or_none(statement)

    async def get_by_id_organization_and_customer(
        self,
        id: UUID,
        organization: UUID,
        customer: UUID,
        *,
        include_deleted: bool = False,
        options: Options = (),
    ) -> LicenseKey | None:
        statement = (
            self.get_base_statement(include_deleted=include_deleted)
            .where(
                LicenseKey.id == id,
                LicenseKey.organization_id == organization,
                LicenseKey.customer_id == customer,
            )
            .options(*options)
        )
        return await self.get_one_or_none(statement)

    async def get_readable_by_key(
        self,
        key: str,
        organization_id: UUID,
        org_ids: set[AccessibleOrganizationID],
        *,
        options: Options = (),
    ) -> LicenseKey | None:
        statement = (
            self.get_statement_by_org_ids(org_ids)
            .where(
                LicenseKey.key == key,
                LicenseKey.organization_id == organization_id,
            )
            .options(*options)
        )
        return await self.get_one_or_none(statement)

    def get_validation_options(self, *, grant_source: bool) -> Options:
        options: Options = (
            joinedload(LicenseKey.customer),
            joinedload(LicenseKey.member),
            joinedload(LicenseKey.benefit),
        )
        if not grant_source:
            return options
        return (
            *options,
            joinedload(LicenseKey.subscription).load_only(
                Subscription.status,
                Subscription.current_period_start,
                Subscription.current_period_end,
                Subscription.cancel_at_period_end,
                Subscription.ends_at,
                raiseload=True,
            ),
            joinedload(LicenseKey.order).load_only(
                Order.created_at, Order.status, raiseload=True
            ),
        )

    async def list_by_customer_and_benefits(
        self, customer_id: UUID, benefit_ids: Sequence[UUID]
    ) -> Sequence[LicenseKey]:
        statement = (
            self.get_base_statement()
            .where(
                LicenseKey.customer_id == customer_id,
                LicenseKey.benefit_id.in_(benefit_ids),
            )
            .options(joinedload(LicenseKey.activations))
        )
        return await self.get_all(statement)

    def get_eager_options(self) -> Options:
        return (
            joinedload(LicenseKey.customer),
            joinedload(LicenseKey.member),
            joinedload(LicenseKey.activations),
            joinedload(LicenseKey.benefit),
        )

    def get_customer_statement(
        self, auth_subject: AuthSubject[Customer | Member]
    ) -> Select[LicenseKey]:
        statement = self.get_base_statement()

        if is_member(auth_subject):
            statement = statement.where(
                LicenseKey.member_id == auth_subject.subject.id,
            )
        else:
            statement = statement.where(
                LicenseKey.customer_id == auth_subject.subject.id,
            )

        return statement

    def get_statement_by_org_ids(
        self, org_ids: set[AccessibleOrganizationID]
    ) -> Select[LicenseKey]:
        statement = self.get_base_statement()
        statement = statement.where(LicenseKey.organization_id.in_(org_ids))
        return statement

    async def get_activation_ids(self, ids: Sequence[UUID]) -> set[UUID]:
        """The ids an activation already holds, deleted ones included."""
        if not ids:
            return set()
        result = await self.session.execute(
            select(LicenseKeyActivation.id).where(LicenseKeyActivation.id.in_(ids))
        )
        return set(result.scalars().all())
