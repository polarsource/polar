from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import Select, func, select, update
from sqlalchemy.orm import contains_eager, joinedload

from polar.authz.types import AccessibleOrganizationID
from polar.kit.anonymization import (
    anonymize_email_for_deletion,
    anonymize_for_deletion,
)
from polar.kit.repository import (
    RepositoryBase,
    RepositorySoftDeletionIDMixin,
    RepositorySoftDeletionMixin,
)
from polar.models.customer import Customer
from polar.models.member import Member, MemberRole


class MemberRepository(
    RepositorySoftDeletionIDMixin[Member, UUID],
    RepositorySoftDeletionMixin[Member],
    RepositoryBase[Member],
):
    model = Member

    async def get_by_customer_and_email(
        self,
        customer: Customer,
        email: str | None = None,
    ) -> Member | None:
        """
        Get a member by customer and email.

        Returns:
            Member if found, None otherwise
        """
        email = email or customer.email
        if email is None:
            return None
        statement = select(Member).where(
            Member.customer_id == customer.id,
            func.lower(Member.email) == email.lower(),
            ~Member.is_deleted,
        )
        return await self.get_one_or_none(statement)

    async def get_by_customer_id_and_email(
        self,
        customer_id: UUID,
        email: str,
    ) -> Member | None:
        """
        Get a member by customer ID and email.

        Returns:
            Member if found, None otherwise
        """
        statement = select(Member).where(
            Member.customer_id == customer_id,
            func.lower(Member.email) == email.lower(),
            ~Member.is_deleted,
        )
        return await self.get_one_or_none(statement)

    async def get_by_customer_id_and_external_id(
        self,
        customer_id: UUID,
        external_id: str,
    ) -> Member | None:
        """
        Get a member by customer ID and external ID.

        Returns:
            Member if found, None otherwise
        """
        statement = select(Member).where(
            Member.customer_id == customer_id,
            Member.external_id == external_id,
            ~Member.is_deleted,
        )
        return await self.get_one_or_none(statement)

    async def get_by_id_and_customer_id(
        self,
        member_id: UUID,
        customer_id: UUID,
    ) -> Member | None:
        """
        Get a member by ID and customer ID.

        Returns:
            Member if found, None otherwise
        """
        statement = select(Member).where(
            Member.id == member_id,
            Member.customer_id == customer_id,
            ~Member.is_deleted,
        )
        return await self.get_one_or_none(statement)

    async def list_by_customer(
        self,
        customer_id: UUID,
        *,
        include_deleted: bool = False,
    ) -> Sequence[Member]:
        statement = self.get_base_statement(include_deleted=include_deleted).where(
            Member.customer_id == customer_id
        )
        return await self.get_all(statement)

    async def anonymize(self, member: Member) -> Member:
        return await self.update(
            member,
            update_dict={
                "email": anonymize_email_for_deletion(member.email, member.created_at),
                "name": anonymize_for_deletion(member.name, member.created_at)
                if member.name
                else member.name,
                "_oauth_accounts": {},
            },
        )

    async def get_owner_by_customer_id(
        self,
        customer_id: UUID,
        *,
        include_deleted: bool = False,
    ) -> Member | None:
        """Get the owner member for a customer.

        A customer must have at most one active owner; raises
        `MultipleResultsFound` otherwise so the invariant violation is loud.

        With `include_deleted`, soft-deleted owners may coexist with the active
        one: the active owner is preferred, then the most recently deleted.
        """
        statement = (
            select(Member)
            .where(
                Member.customer_id == customer_id,
                Member.role == MemberRole.owner,
            )
            .options(joinedload(Member.customer).joinedload(Customer.organization))
        )
        if include_deleted:
            statement = statement.order_by(
                Member.deleted_at.desc().nulls_first()
            ).limit(1)
        else:
            statement = statement.where(~Member.is_deleted)
        return await self.get_one_or_none(statement)

    async def transfer_ownership(
        self,
        *,
        current_owner: Member,
        new_owner: Member,
    ) -> None:
        """Swap the `owner` role from one member to another, and refresh both
        instances so their in-memory `role` matches the DB.

        The partial unique index on `(customer_id) WHERE role = 'owner'` is
        non-deferrable and evaluated per-row, so a single CASE-based UPDATE
        can momentarily produce two owner rows depending on physical row
        order and trip the constraint. We demote the current owner first so
        the customer briefly has zero owners (allowed by the partial index),
        then promote the new owner.
        """
        await self.session.execute(
            update(Member)
            .where(Member.id == current_owner.id)
            .values(role=MemberRole.billing_manager)
        )
        await self.session.execute(
            update(Member)
            .where(Member.id == new_owner.id)
            .values(role=MemberRole.owner)
        )
        await self.session.refresh(current_owner, attribute_names=["role"])
        await self.session.refresh(new_owner, attribute_names=["role"])

    async def list_by_email_and_organization(
        self,
        email: str,
        organization_id: UUID,
    ) -> Sequence[Member]:
        """
        Get all members with the given email in the organization.
        Used for customer portal email disambiguation when a user's email
        belongs to multiple customers.
        """
        statement = (
            select(Member)
            .join(Member.customer)
            .where(
                Customer.can_authenticate,
                Customer.organization_id == organization_id,
                func.lower(Member.email) == email.lower(),
                Member.organization_id == organization_id,
                ~Member.is_deleted,
            )
            .options(contains_eager(Member.customer))
        )
        return await self.get_all(statement)

    def get_statement_by_org_ids(
        self, org_ids: set[AccessibleOrganizationID]
    ) -> Select[Member]:
        return self.get_base_statement().where(Member.organization_id.in_(org_ids))
