from collections.abc import Sequence
from datetime import datetime
from typing import Any
from uuid import UUID

import structlog
from pydantic import MISSING
from sqlalchemy import Select, UnaryExpression, asc, desc
from sqlalchemy.exc import IntegrityError, MultipleResultsFound
from sqlalchemy.orm import joinedload
from sqlalchemy.sql.elements import OrderByList

from polar.auth.models import AuthSubject, Organization, Platform, User
from polar.auth.permission import OrganizationPermission
from polar.authz.service import assert_resource_permission, get_accessible_org_ids
from polar.authz.types import AccessibleOrganizationID
from polar.customer.repository import CustomerRepository
from polar.customer_seat.repository import CustomerSeatRepository
from polar.exceptions import (
    NotPermitted,
    PolarError,
    PolarRequestValidationError,
    ResourceNotFound,
)
from polar.kit.pagination import PaginationParams
from polar.kit.repository import Options
from polar.kit.sorting import Sorting
from polar.models.customer import Customer, CustomerType
from polar.models.member import Member, MemberRole
from polar.models.organization import Organization as OrgModel
from polar.models.webhook_endpoint import WebhookEventType
from polar.organization.repository import OrganizationRepository
from polar.postgres import AsyncReadSession, AsyncSession
from polar.webhook.service import webhook as webhook_service
from polar.worker import enqueue_job

from .repository import MemberRepository
from .sorting import MemberSortProperty

log = structlog.get_logger()


class AmbiguousExternalCustomerID(PolarError):
    def __init__(self, external_customer_id: str) -> None:
        self.external_customer_id = external_customer_id
        super().__init__(
            "Several customers across your organizations share this external "
            "customer ID. Use an organization-scoped token, the Polar customer "
            "ID, or a unique external ID to disambiguate.",
            409,
        )


class MemberService:
    async def list(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        *,
        customer_id: UUID | None = None,
        external_customer_id: str | None = None,
        role: MemberRole | None = None,
        pagination: PaginationParams,
        sorting: Sequence[Sorting[MemberSortProperty]] = (
            (MemberSortProperty.created_at, True),
        ),
    ) -> tuple[Sequence[Member], int]:
        """List members with pagination and filtering."""
        repository = MemberRepository.from_session(session)
        org_ids = await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.customers_read
        )
        statement = repository.get_statement_by_org_ids(org_ids)

        if customer_id is not None:
            statement = statement.where(Member.customer_id == customer_id)

        if external_customer_id is not None:
            statement = statement.join(Customer).where(
                Customer.external_id == external_customer_id
            )

        return await self._paginate(
            repository, statement, role=role, pagination=pagination, sorting=sorting
        )

    async def list_for_customer(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        *,
        customer_id: UUID | None = None,
        external_customer_id: str | None = None,
        role: MemberRole | None = None,
        pagination: PaginationParams,
        sorting: Sequence[Sorting[MemberSortProperty]] = (
            (MemberSortProperty.created_at, True),
        ),
    ) -> tuple[Sequence[Member], int]:
        """
        List the members of a customer resolved by its internal or external ID.

        Raises:
            ResourceNotFound: If the customer is not found or not accessible
            AmbiguousExternalCustomerID: If the external ID matches several customers
        """
        repository = MemberRepository.from_session(session)
        org_ids = await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.customers_read
        )
        customer = await self._get_readable_customer(
            session,
            org_ids,
            customer_id=customer_id,
            external_customer_id=external_customer_id,
        )
        statement = repository.get_statement_by_org_ids(org_ids).where(
            Member.customer_id == customer.id
        )

        return await self._paginate(
            repository, statement, role=role, pagination=pagination, sorting=sorting
        )

    async def _paginate(
        self,
        repository: MemberRepository,
        statement: Select[Member],
        *,
        role: MemberRole | None,
        pagination: PaginationParams,
        sorting: Sequence[Sorting[MemberSortProperty]],
    ) -> tuple[Sequence[Member], int]:
        if role is not None:
            statement = statement.where(Member.role == role)

        order_by_clauses: list[OrderByList | UnaryExpression[Any]] = []
        for criterion, is_desc in sorting:
            clause_function = desc if is_desc else asc
            if criterion == MemberSortProperty.created_at:
                order_by_clauses.append(clause_function(Member.created_at))
        statement = statement.order_by(*order_by_clauses)

        return await repository.paginate(
            statement, limit=pagination.limit, page=pagination.page
        )

    async def _get_readable_customer(
        self,
        session: AsyncReadSession | AsyncSession,
        org_ids: set[AccessibleOrganizationID],
        *,
        customer_id: UUID | None,
        external_customer_id: str | None,
        options: Options = (),
    ) -> Customer:
        if customer_id is not None and external_customer_id is not None:
            raise ValueError(
                "Provide either customer_id or external_customer_id, not both."
            )

        customer_repository = CustomerRepository.from_session(session)
        if customer_id is not None:
            customer = await customer_repository.get_readable_by_id(
                org_ids, customer_id, options=options
            )
        elif external_customer_id is not None:
            try:
                customer = await customer_repository.get_readable_by_external_id(
                    org_ids, external_customer_id, options=options
                )
            except MultipleResultsFound as e:
                raise AmbiguousExternalCustomerID(external_customer_id) from e
        else:
            raise ResourceNotFound("Customer not found")

        if customer is None:
            raise ResourceNotFound("Customer not found")

        return customer

    async def get(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        id: UUID,
    ) -> Member | None:
        """Get a member by ID if the auth subject has access to it."""
        repository = MemberRepository.from_session(session)
        org_ids = await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.customers_read
        )
        statement = repository.get_statement_by_org_ids(org_ids).where(Member.id == id)
        return await repository.get_one_or_none(statement)

    async def get_for_customer(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        customer_id: UUID,
        member_id: UUID,
    ) -> Member | None:
        """Get a member by ID, scoped to a customer the auth subject can access."""
        member = await self.get(session, auth_subject, member_id)
        if member is None or member.customer_id != customer_id:
            return None
        return member

    async def get_by_external_id(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        external_id: str,
        *,
        customer_id: UUID | None = None,
        external_customer_id: str | None = None,
    ) -> Member | None:
        """Get a member by external ID if the auth subject has access to it."""
        repository = MemberRepository.from_session(session)
        org_ids = await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.customers_read
        )

        # Resolve the customer first so an ambiguous external customer ID always
        # surfaces as a 409, regardless of how many members happen to match.
        if external_customer_id is not None:
            customer_repository = CustomerRepository.from_session(session)
            try:
                customer = await customer_repository.get_readable_by_external_id(
                    org_ids, external_customer_id
                )
            except MultipleResultsFound as e:
                raise AmbiguousExternalCustomerID(external_customer_id) from e
            if customer is None:
                return None
            customer_id = customer.id

        statement = repository.get_statement_by_org_ids(org_ids).where(
            Member.external_id == external_id
        )
        if customer_id is not None:
            statement = statement.where(Member.customer_id == customer_id)

        return await repository.get_one_or_none(statement)

    async def delete(
        self,
        session: AsyncSession,
        member: Member,
    ) -> Member:
        """
        Soft delete a member.

        Any active seats assigned to this member will be automatically revoked
        before deletion.

        Args:
            session: Database session
            member: Member to delete

        Returns:
            Deleted Member

        Raises:
            PolarRequestValidationError: If trying to delete the only owner
        """
        repository = MemberRepository.from_session(session)

        # Prevent deleting the only owner
        if member.role == MemberRole.owner:
            members = await repository.list_by_customer(member.customer_id)
            owner_count = sum(1 for m in members if m.role == MemberRole.owner)
            if owner_count <= 1:
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "value_error",
                            "loc": ("body",),
                            "msg": "Cannot delete the only owner. Transfer ownership first.",
                            "input": str(member.id),
                        }
                    ]
                )

        enqueue_job("customer_seat.revoke_seats_for_member", member_id=member.id)

        from polar.benefit.grant.service import (
            benefit_grant as benefit_grant_service,
        )

        await benefit_grant_service.enqueue_member_grant_deletions(session, member.id)

        deleted_member = await repository.soft_delete(member)
        log.info(
            "member.delete.success",
            member_id=member.id,
            customer_id=member.customer_id,
            organization_id=member.organization_id,
        )

        organization_repository = OrganizationRepository.from_session(session)
        organization = await organization_repository.get_by_id(member.organization_id)
        if organization:
            await webhook_service.send(
                session,
                organization,
                WebhookEventType.member_deleted,
                deleted_member,
            )

        return deleted_member

    async def delete_by_customer(
        self,
        session: AsyncSession,
        customer_id: UUID,
    ) -> Sequence[Member]:
        """
        Soft-delete all members for a customer.

        Unlike delete(), this skips the owner guard since the entire
        customer is being removed.
        """
        from polar.benefit.grant.service import (
            benefit_grant as benefit_grant_service,
        )

        repository = MemberRepository.from_session(session)
        members = await repository.list_by_customer(customer_id)

        if not members:
            return []

        organization_repository = OrganizationRepository.from_session(session)
        organization = await organization_repository.get_by_id(
            members[0].organization_id
        )

        deleted: list[Member] = []
        for member in members:
            enqueue_job("customer_seat.revoke_seats_for_member", member_id=member.id)
            await benefit_grant_service.enqueue_member_grant_deletions(
                session, member.id
            )
            deleted_member = await repository.soft_delete(member)
            log.info(
                "member.delete.success",
                member_id=member.id,
                customer_id=member.customer_id,
                organization_id=member.organization_id,
            )

            if organization:
                await webhook_service.send(
                    session,
                    organization,
                    WebhookEventType.member_deleted,
                    deleted_member,
                )
            deleted.append(deleted_member)

        return deleted

    async def sync_owner(
        self,
        session: AsyncSession,
        customer: Customer,
    ) -> None:
        """Mirror customer.email and customer.name to the owner member of an
        individual customer. Email drift causes the portal sign-in flow to
        auto-create a duplicate owner (the owner-by-email lookup misses the
        drifted row); name drift shows a stale name in the customer portal.
        Team customers legitimately have members with distinct details, so
        they are skipped."""
        if customer.type != CustomerType.individual:
            return

        repository = MemberRepository.from_session(session)
        owner = await repository.get_owner_by_customer_id(customer.id)
        if owner is None:
            return

        update_dict: dict[str, str | None] = {}
        if customer.email is not None and owner.email.lower() != customer.email.lower():
            update_dict["email"] = customer.email
        if owner.name != customer.name:
            update_dict["name"] = customer.name
        if not update_dict:
            return

        await repository.update(owner, update_dict=update_dict)
        log.info(
            "member.sync_owner",
            customer_id=customer.id,
            member_id=owner.id,
            organization_id=customer.organization_id,
            fields=sorted(update_dict),
        )

    async def create_owner_member(
        self,
        session: AsyncSession,
        customer: Customer,
        organization: OrgModel,
        *,
        owner_email: str | None = None,
        owner_name: str | None = None,
        owner_external_id: str | None = None,
        send_webhook: bool = True,
    ) -> Member | None:
        """
        Create an owner member for a customer.

        Args:
            session: Database session
            customer: Customer to create member for
            organization: Organization the customer belongs to
            owner_email: Optional override for member email (defaults to customer.email)
            owner_name: Optional override for member name (defaults to customer.name)
            owner_external_id: Optional override for member external_id (defaults to customer.external_id)

        Returns:
            The created or existing owner Member.
        """
        repository = MemberRepository.from_session(session)

        raw_email = owner_email or customer.email
        if raw_email is None:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "email"),
                        "msg": "An email is required to create an owner member.",
                        "input": None,
                    }
                ]
            )
        email = raw_email.strip()
        name = owner_name or customer.name
        external_id = owner_external_id or customer.external_id

        # A customer has at most one owner. Short-circuit on any existing owner
        # regardless of email — if we only dedupe by (customer_id, email), a drifted
        # owner.email (e.g., typo in original email that was later corrected on the
        # customer) produces a duplicate owner on the next sign-in.
        existing_owner = await repository.get_owner_by_customer_id(customer.id)
        if existing_owner is not None:
            customer.owner = existing_owner
            log.debug(
                "member.create_owner_member.skipped",
                reason="owner_already_exists",
                customer_id=customer.id,
                member_id=existing_owner.id,
            )
            return existing_owner

        member = Member(
            customer_id=customer.id,
            organization_id=organization.id,
            email=email,
            name=name,
            external_id=external_id,
            role=MemberRole.owner,
            created_at=customer.created_at,
        )

        try:
            async with session.begin_nested():
                created_member = await repository.create(member, flush=True)
        except IntegrityError as e:
            database_error = getattr(e.orig, "__cause__", None)
            log.info(
                "member.create_owner_member.constraint_violation",
                customer_id=customer.id,
                organization_id=organization.id,
                error_type=type(e).__name__,
                sqlstate=getattr(e.orig, "sqlstate", None),
                table_name=getattr(database_error, "table_name", None),
                column_name=getattr(database_error, "column_name", None),
                constraint_name=getattr(database_error, "constraint_name", None),
                reason="Likely race condition - member already exists",
            )
            existing_owner = await repository.get_owner_by_customer_id(customer.id)
            if existing_owner is not None:
                customer.owner = existing_owner
                log.info(
                    "member.create_owner_member.found_existing",
                    customer_id=customer.id,
                    member_id=existing_owner.id,
                )
                return existing_owner

            # A member already holds the customer's own email, so that member is
            # the customer: promote it instead of inserting a second row.
            constraint_name = getattr(database_error, "constraint_name", None)
            if (
                constraint_name
                == "members_customer_id_email_case_insensitive_active_key"
            ):
                colliding_member = await repository.get_by_customer_id_and_email(
                    customer.id, email
                )
                if colliding_member is not None:
                    await repository.update(
                        colliding_member, update_dict={"role": MemberRole.owner}
                    )
                    customer.owner = colliding_member
                    log.info(
                        "member.create_owner_member.promoted_existing",
                        customer_id=customer.id,
                        member_id=colliding_member.id,
                    )
                    if send_webhook:
                        await webhook_service.send(
                            session,
                            organization,
                            WebhookEventType.member_updated,
                            colliding_member,
                        )
                    return colliding_member

            # Weird state: IntegrityError but no owner exists
            # Re-raise to fail customer creation and maintain data consistency
            log.error(
                "member.create_owner_member.integrity_error_no_member",
                customer_id=customer.id,
                organization_id=organization.id,
                error_type=type(e).__name__,
                sqlstate=getattr(e.orig, "sqlstate", None),
                table_name=getattr(database_error, "table_name", None),
                column_name=getattr(database_error, "column_name", None),
                constraint_name=getattr(database_error, "constraint_name", None),
            )
            raise
        else:
            customer.owner = created_member
            log.info(
                "member.create_owner_member.success",
                customer_id=customer.id,
                member_id=created_member.id,
                organization_id=organization.id,
            )
            if send_webhook:
                await webhook_service.send(
                    session,
                    organization,
                    WebhookEventType.member_created,
                    created_member,
                )
            return created_member

    async def get_or_create_by_email(
        self,
        session: AsyncSession,
        *,
        customer_id: UUID,
        organization_id: UUID,
        email: str,
        name: str | None = None,
        external_id: str | None = None,
        role: MemberRole = MemberRole.member,
    ) -> Member:
        """
        Get or create a member by email under a customer.

        Consolidated get-or-create pattern that handles:
        - Returning existing active members
        - Race condition retries on IntegrityError
        - Email normalization (strip whitespace)
        """
        email = email.strip()

        repository = MemberRepository.from_session(session)

        existing = await repository.get_by_customer_id_and_email(customer_id, email)
        if existing:
            return existing
        member = Member(
            customer_id=customer_id,
            organization_id=organization_id,
            email=email,
            name=name,
            external_id=external_id,
            role=role,
        )

        try:
            async with session.begin_nested():
                created = await repository.create(member, flush=True)
        except IntegrityError:
            # Race condition: another transaction created the member concurrently.
            log.info(
                "member.get_or_create_by_email.integrity_error_retry",
                customer_id=customer_id,
                organization_id=organization_id,
                role=role,
            )
            existing = await repository.get_by_customer_id_and_email(customer_id, email)
            if existing:
                return existing
            raise
        else:
            log.info(
                "member.get_or_create_by_email.created",
                member_id=created.id,
                customer_id=customer_id,
                organization_id=organization_id,
                role=created.role,
            )
            return created

    async def list_by_customer(
        self,
        session: AsyncReadSession,
        customer_id: UUID,
    ) -> Sequence[Member]:
        repository = MemberRepository.from_session(session)
        return await repository.list_by_customer(customer_id)

    async def get_by_customer_and_id(
        self,
        session: AsyncReadSession,
        customer_id: UUID,
        member_id: UUID,
    ) -> Member | None:
        """Get a member by customer ID and member ID."""
        repository = MemberRepository.from_session(session)
        return await repository.get_by_id_and_customer_id(member_id, customer_id)

    async def add_to_customer(
        self,
        session: AsyncSession,
        customer: Customer,
        *,
        email: str,
        name: str | None = None,
        role: MemberRole = MemberRole.member,
    ) -> Member:
        """
        Add a member to a customer.

        Args:
            session: Database session
            customer: Customer to add member to
            email: Email address of the member
            name: Optional name of the member
            role: Role of the member (defaults to member)

        Returns:
            Created or existing Member
        """
        return await self.get_or_create_by_email(
            session,
            customer_id=customer.id,
            organization_id=customer.organization_id,
            email=email,
            name=name,
            role=role,
        )

    async def create(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        *,
        customer_id: UUID | None = None,
        external_customer_id: str | None = None,
        email: str,
        name: str | None = None,
        external_id: str | None = None,
        role: MemberRole = MemberRole.member,
        created_at: datetime | None = None,
    ) -> Member:
        """
        Create a new member for a customer.

        The customer is resolved by either its internal ID (`customer_id`) or its
        external ID (`external_customer_id`); exactly one must be provided.

        Args:
            session: Database session
            auth_subject: Authenticated user/organization
            customer_id: ID of the customer to add member to
            external_customer_id: External ID of the customer to add member to
            email: Email address of the member
            name: Optional name of the member
            external_id: Optional external ID of the member
            role: Role of the member (defaults to member)

        Returns:
            Created Member

        Raises:
            ResourceNotFound: If customer not found or not accessible
            NotPermitted: If no permission to add members
        """
        org_ids = await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.customers_read
        )
        customer = await self._get_readable_customer(
            session,
            org_ids,
            customer_id=customer_id,
            external_customer_id=external_customer_id,
            options=(joinedload(Customer.organization),),
        )
        await assert_resource_permission(
            session, auth_subject, customer, OrganizationPermission.customers_manage
        )
        customer_id = customer.id

        email = email.strip()

        repository = MemberRepository.from_session(session)

        # Individual customers can only have 1 member (the owner)
        if customer.type == CustomerType.individual:
            existing_members = await repository.list_by_customer(customer_id)
            active_members = [m for m in existing_members if not m.is_deleted]
            if len(active_members) >= 1:
                raise NotPermitted(
                    "Individual customers can only have one member (the owner). "
                    "Upgrade to a team customer to add more members."
                )

        existing_member = await repository.get_by_customer_and_email(
            customer, email=email
        )
        if existing_member:
            log.info(
                "member.create.already_exists",
                customer_id=customer_id,
                organization_id=customer.organization_id,
                existing_member_id=existing_member.id,
                role=existing_member.role,
            )
            return existing_member

        if (
            external_id is not None
            and await repository.get_by_customer_id_and_external_id(
                customer_id, external_id
            )
        ):
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "external_id"),
                        "msg": "A member with this external ID already exists.",
                        "input": external_id,
                    }
                ]
            )

        member = Member(
            customer_id=customer_id,
            organization_id=customer.organization_id,
            email=email,
            name=name,
            external_id=external_id,
            role=role,
        )
        if created_at is not None:
            member.created_at = created_at

        try:
            async with session.begin_nested():
                created_member = await repository.create(member, flush=True)
        except IntegrityError as e:
            database_error = getattr(e.orig, "__cause__", None)
            log.warning(
                "member.create.constraint_violation",
                customer_id=customer_id,
                organization_id=customer.organization_id,
                role=role,
                error_type=type(e).__name__,
                sqlstate=getattr(e.orig, "sqlstate", None),
                table_name=getattr(database_error, "table_name", None),
                column_name=getattr(database_error, "column_name", None),
                constraint_name=getattr(database_error, "constraint_name", None),
            )
            existing_member = await repository.get_by_customer_and_email(
                customer, email=email
            )
            if existing_member:
                log.info(
                    "member.create.found_existing_after_error",
                    customer_id=customer_id,
                    member_id=existing_member.id,
                )
                return existing_member
            raise
        else:
            log.info(
                "member.create.success",
                customer_id=customer_id,
                member_id=created_member.id,
                organization_id=customer.organization_id,
                role=role,
            )
            await webhook_service.send(
                session,
                customer.organization,
                WebhookEventType.member_created,
                created_member,
            )
            return created_member

    async def _validate_email_change(
        self,
        session: AsyncSession,
        member: Member,
        new_email: str,
    ) -> None:
        # An individual customer's only member is its owner, whose email is
        # auto-synced from customer.email (see sync_owner). A direct edit
        # would be silently reverted and could spawn a duplicate owner on portal
        # sign-in.
        customer_repository = CustomerRepository.from_session(session)
        customer = await customer_repository.get_by_id(member.customer_id)
        if customer is not None and customer.type == CustomerType.individual:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "email"),
                        "msg": (
                            "Cannot change the email of an individual customer's "
                            "owner. Update the customer's email instead."
                        ),
                        "input": new_email,
                    }
                ]
            )

        repository = MemberRepository.from_session(session)
        existing = await repository.get_by_customer_id_and_email(
            member.customer_id, new_email
        )
        if existing is not None and existing.id != member.id:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "email"),
                        "msg": "A member with this email already exists for this customer.",
                        "input": new_email,
                    }
                ]
            )

    async def update(
        self,
        session: AsyncSession,
        member: Member,
        *,
        name: str | MISSING = MISSING,
        role: MemberRole | MISSING = MISSING,
        caller_member: Member | None = None,
        allow_ownership_transfer: bool = False,
        email: str | MISSING = MISSING,
    ) -> Member:
        """
        Update a member.

        Args:
            session: Database session
            member: Member to update
            name: Optional new name
            role: Optional new role
            email: Optional new email. Cannot be changed for the owner of an
                   individual customer.
            caller_member: The member making the request (for customer portal ownership transfer)
            allow_ownership_transfer: If True, allows ownership transfer without caller_member
                                      (for admin API). The existing owner will be demoted.

        For ownership transfer:
            - Customer portal: Only the current owner can transfer ownership (via caller_member)
            - Admin API: Set allow_ownership_transfer=True to transfer ownership
            - When promoting to owner, the existing owner is automatically demoted to billing_manager
        """
        repository = MemberRepository.from_session(session)
        transferred = False
        current_owner: Member | None = None

        if role is not MISSING and member.role != role:
            members = await repository.list_by_customer(member.customer_id)
            owner_count = sum(1 for m in members if m.role == MemberRole.owner)

            is_current_owner = member.role == MemberRole.owner
            is_becoming_owner = role == MemberRole.owner
            is_losing_owner_role = is_current_owner and not is_becoming_owner
            is_gaining_owner_role = is_becoming_owner and not is_current_owner

            # Handle ownership transfer
            if is_gaining_owner_role and owner_count >= 1:
                # Check if caller has permission to transfer ownership
                caller_is_owner = (
                    caller_member is not None and caller_member.role == MemberRole.owner
                )
                if not caller_is_owner and not allow_ownership_transfer:
                    raise PolarRequestValidationError(
                        [
                            {
                                "type": "value_error",
                                "loc": ("body", "role"),
                                "msg": "Only the owner can transfer ownership.",
                                "input": role,
                            }
                        ]
                    )

                current_owner = (
                    caller_member
                    if caller_is_owner and caller_member is not None
                    else next(m for m in members if m.role == MemberRole.owner)
                )
                await repository.transfer_ownership(
                    current_owner=current_owner, new_owner=member
                )
                transferred = True
                log.info(
                    "member.update.ownership_transfer",
                    old_owner_id=current_owner.id,
                    new_owner_id=member.id,
                    customer_id=member.customer_id,
                    transfer_kind="admin" if allow_ownership_transfer else "portal",
                )

            # Prevent removing the last owner
            if is_losing_owner_role and owner_count <= 1:
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "value_error",
                            "loc": ("body", "role"),
                            "msg": "Cannot change role. Customer must have exactly one owner.",
                            "input": role,
                        }
                    ]
                )

        new_email: str | None = None
        if email is not MISSING and email.strip() != member.email:
            new_email = email.strip()
            await self._validate_email_change(session, member, new_email)

        update_dict = {}
        if isinstance(name, str):
            update_dict["name"] = name
        if role is not MISSING and role != member.role and not transferred:
            update_dict["role"] = role
        if new_email is not None:
            update_dict["email"] = new_email

        if not update_dict and not transferred:
            return member

        updated_member = (
            await repository.update(member, update_dict=update_dict)
            if update_dict
            else member
        )

        if new_email is not None:
            seat_repository = CustomerSeatRepository.from_session(session)
            await seat_repository.update_email_by_member_id(member.id, new_email)

        log.info(
            "member.update.success",
            member_id=member.id,
            customer_id=member.customer_id,
            organization_id=member.organization_id,
            updated_fields=list(update_dict.keys()),
        )

        organization_repository = OrganizationRepository.from_session(session)
        organization = await organization_repository.get_by_id(member.organization_id)
        if organization:
            # Ownership transfer changes two members' roles: the new owner is
            # promoted and the previous owner is demoted to billing_manager.
            # Emit the demoted owner's event first, mirroring transfer_ownership's
            # own demote-then-promote ordering, so subscribers never briefly see
            # two owners and stay in sync with the DB for the former owner.
            if transferred and current_owner is not None:
                await webhook_service.send(
                    session,
                    organization,
                    WebhookEventType.member_updated,
                    current_owner,
                )
            await webhook_service.send(
                session,
                organization,
                WebhookEventType.member_updated,
                updated_member,
            )

        return updated_member


member_service = MemberService()
