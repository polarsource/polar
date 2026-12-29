import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any
from urllib.parse import urlencode

import structlog
from pydantic import MISSING, TypeAdapter
from sqlalchemy import UnaryExpression, asc, desc, func
from sqlalchemy.exc import IntegrityError, MultipleResultsFound
from sqlalchemy.orm import joinedload
from sqlalchemy.sql.elements import OrderByList

from polar.auth.models import AuthSubject
from polar.auth.permission import OrganizationPermission
from polar.authz.service import (
    assert_organization_permission,
    get_accessible_org_ids,
)
from polar.benefit.grant.repository import BenefitGrantRepository
from polar.config import settings
from polar.customer_meter.repository import CustomerMeterRepository
from polar.customer_session.service import customer_session as customer_session_service
from polar.exceptions import PolarRequestValidationError, ValidationError
from polar.kit.address import Address
from polar.kit.anonymization import (
    ANONYMIZED_EMAIL_DOMAIN,
    anonymize_email_for_deletion,
    anonymize_for_deletion,
)
from polar.kit.email import EmailNotValidError, normalize_email
from polar.kit.metadata import MetadataQuery, apply_metadata_clause
from polar.kit.pagination import PaginationParams
from polar.kit.sorting import Sorting
from polar.kit.time_queries import TimeInterval, is_under_limits
from polar.kit.utils import utc_now
from polar.kit.versioning import all_api_versions
from polar.member.repository import MemberRepository
from polar.member.service import AmbiguousExternalCustomerID, member_service
from polar.member_session.repository import MemberSessionRepository
from polar.member_session.service import member_session as member_session_service
from polar.models import (
    BenefitGrant,
    Customer,
    CustomerMeter,
    Member,
    Order,
    Organization,
    PaymentMethod,
    Platform,
    Subscription,
    User,
)
from polar.models.customer import CustomerType
from polar.models.member import MemberRole
from polar.models.webhook_endpoint import CustomerWebhookEventType, WebhookEventType
from polar.order.repository import OrderRepository
from polar.organization.resolver import get_payload_organization
from polar.payment_method.repository import PaymentMethodRepository
from polar.postgres import AsyncReadSession, AsyncSession
from polar.redis import Redis
from polar.reducer.service import reducer as reducer_service
from polar.subscription.repository import SubscriptionRepository
from polar.tax.tax_id import InvalidTaxID, TaxID, validate_tax_id
from polar.user_organization.service import (
    user_organization as user_organization_service,
)
from polar.webhook.service import webhook as webhook_service
from polar.worker import enqueue_job

from .repository import CustomerRepository
from .schemas.customer import (
    CustomerIndividualCreate,
    CustomerTeamCreate,
    CustomerUpdate,
    CustomerUpdateExternalID,
)
from .schemas.state import CustomerState
from .sorting import CustomerSortProperty

log = structlog.get_logger()

# Pydantic TypeAdapter to validate/serialize the CustomerState union type
_CustomerStateAdapter: TypeAdapter[CustomerState] = TypeAdapter(CustomerState)


class CustomerService:
    async def list(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        *,
        organization_id: Sequence[uuid.UUID] | None = None,
        email: str | None = None,
        metadata: MetadataQuery | None = None,
        query: str | None = None,
        active: bool | None = None,
        pagination: PaginationParams,
        sorting: Sequence[Sorting[CustomerSortProperty]] = (
            (CustomerSortProperty.created_at, True),
        ),
    ) -> tuple[Sequence[Customer], int]:
        repository = CustomerRepository.from_session(session)
        org_ids = await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.customers_read
        )
        statement = repository.get_statement_by_org_ids(org_ids)

        if organization_id is not None:
            statement = statement.where(Customer.organization_id.in_(organization_id))

        if email is not None:
            statement = statement.where(func.lower(Customer.email) == email.lower())

        if metadata is not None:
            statement = apply_metadata_clause(Customer, statement, metadata)

        if query is not None:
            statement = statement.where(repository.get_search_clause(query))

        if active is not None:
            statement = statement.where(repository.get_active_clause(active))

        order_by_clauses: list[OrderByList | UnaryExpression[Any]] = []
        for criterion, is_desc in sorting:
            clause_function = desc if is_desc else asc
            if criterion == CustomerSortProperty.created_at:
                order_by_clauses.append(clause_function(Customer.created_at))
            elif criterion == CustomerSortProperty.email:
                order_by_clauses.append(clause_function(Customer.email))
            elif criterion == CustomerSortProperty.customer_name:
                order_by_clauses.append(clause_function(Customer.name))
        statement = statement.order_by(*order_by_clauses)

        return await repository.paginate(
            statement, limit=pagination.limit, page=pagination.page
        )

    async def get_growth(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        *,
        organization_id: uuid.UUID,
        start: datetime,
        end: datetime,
        interval: TimeInterval,
    ) -> Sequence[tuple[datetime, int, int]]:
        await assert_organization_permission(
            session,
            auth_subject,
            organization_id,
            OrganizationPermission.customers_read,
        )

        if not is_under_limits(start.date(), end.date(), interval):
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("query", "interval"),
                        "msg": (
                            "The interval is too small for the given date range. "
                            "Use a larger interval or reduce the date range."
                        ),
                        "input": interval,
                    }
                ]
            )

        repository = CustomerRepository.from_session(session)
        return await repository.get_growth_per_period(
            organization_id, start=start, end=end, interval=interval
        )

    async def get_top_by_revenue(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        *,
        organization_id: uuid.UUID,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = 10,
    ) -> Sequence[tuple[Customer, int, int]]:
        await assert_organization_permission(
            session,
            auth_subject,
            organization_id,
            OrganizationPermission.customers_read,
        )
        order_repository = OrderRepository.from_session(session)
        return await order_repository.get_revenue_by_customer(
            organization_id, start=start, end=end, limit=limit
        )

    async def get(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        id: uuid.UUID,
    ) -> Customer | None:
        repository = CustomerRepository.from_session(session)
        org_ids = await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.customers_read
        )
        statement = (
            repository.get_statement_by_org_ids(org_ids)
            .where(Customer.id == id)
            .options(joinedload(Customer.organization))
        )
        return await repository.get_one_or_none(statement)

    async def get_external(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        external_id: str,
    ) -> Customer | None:
        repository = CustomerRepository.from_session(session)
        org_ids = await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.customers_read
        )
        statement = (
            repository.get_statement_by_org_ids(org_ids)
            .where(Customer.external_id == external_id)
            .options(joinedload(Customer.organization))
        )
        try:
            return await repository.get_one_or_none(statement)
        except MultipleResultsFound as e:
            raise AmbiguousExternalCustomerID(external_id) from e

    async def create(
        self,
        session: AsyncSession,
        customer_create: CustomerIndividualCreate | CustomerTeamCreate,
        auth_subject: AuthSubject[Platform | User | Organization],
        *,
        created_at: datetime | None = None,
    ) -> Customer:
        organization = await get_payload_organization(
            session, auth_subject, customer_create
        )
        await assert_organization_permission(
            session,
            auth_subject,
            organization.id,
            OrganizationPermission.customers_manage,
        )
        repository = CustomerRepository.from_session(session)

        errors: list[ValidationError] = []

        if (
            customer_create.email is not None
            and await repository.get_by_email_and_organization(
                customer_create.email, organization.id
            )
        ):
            errors.append(
                {
                    "type": "value_error",
                    "loc": ("body", "email"),
                    "msg": "A customer with this email address already exists.",
                    "input": customer_create.email,
                }
            )

        if customer_create.external_id is not None and (
            await repository.get_by_external_id_and_organization(
                customer_create.external_id, organization.id
            )
        ):
            errors.append(
                {
                    "type": "value_error",
                    "loc": ("body", "external_id"),
                    "msg": "A customer with this external ID already exists.",
                    "input": customer_create.external_id,
                }
            )

        if errors:
            raise PolarRequestValidationError(errors)

        validated_tax_id = None
        if customer_create.tax_id is not None:
            if customer_create.billing_address is None:
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "missing",
                            "loc": ("body", "billing_address"),
                            "msg": "Country is required to validate tax ID.",
                            "input": None,
                        }
                    ]
                )
            try:
                validated_tax_id = validate_tax_id(
                    customer_create.tax_id,
                    customer_create.billing_address.country,
                )
            except InvalidTaxID as e:
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "invalid",
                            "loc": ("body", "tax_id"),
                            "msg": "Invalid tax ID.",
                            "input": customer_create.tax_id,
                        }
                    ]
                ) from e

        customer_obj = Customer(
            organization=organization,
            **customer_create.model_dump(
                exclude={"organization_id", "owner", "tax_id"},
                by_alias=True,
            ),
            tax_id=validated_tax_id,
        )
        if created_at is not None:
            customer_obj.created_at = created_at

        return await self._persist_customer(
            session,
            customer_obj,
            organization,
            send_webhooks=True,
            owner_email=(
                customer_create.owner.email if customer_create.owner else None
            ),
            owner_name=(customer_create.owner.name if customer_create.owner else None),
            owner_external_id=(
                customer_create.owner.external_id if customer_create.owner else None
            ),
        )

    async def create_for_organization(
        self,
        session: AsyncSession,
        organization: Organization,
        *,
        email: str,
        name: str | None = None,
        billing_address: Address | None = None,
        stripe_customer_id: str | None = None,
        tax_id: TaxID | None = None,
        send_webhooks: bool = False,
    ) -> Customer:
        """Create a customer for a known organization (internal flows)."""
        repository = CustomerRepository.from_session(session)

        if await repository.get_by_email_and_organization(email, organization.id):
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "email"),
                        "msg": "A customer with this email address already exists.",
                        "input": email,
                    }
                ]
            )

        customer_obj = Customer(
            email=email,
            name=name,
            billing_address=billing_address,
            stripe_customer_id=stripe_customer_id,
            tax_id=tax_id,
            organization=organization,
        )

        return await self._persist_customer(
            session,
            customer_obj,
            organization,
            send_webhooks=send_webhooks,
        )

    async def _persist_customer(
        self,
        session: AsyncSession,
        customer: Customer,
        organization: Organization,
        *,
        send_webhooks: bool,
        owner_email: str | None = None,
        owner_name: str | None = None,
        owner_external_id: str | None = None,
    ) -> Customer:
        repository = CustomerRepository.from_session(session)
        try:
            if send_webhooks:
                async with repository.create_context(customer) as created:
                    owner = await member_service.create_owner_member(
                        session,
                        created,
                        organization,
                        owner_email=owner_email,
                        owner_name=owner_name,
                        owner_external_id=owner_external_id,
                    )
            else:
                created = await repository.create(customer, flush=True)
                owner = await member_service.create_owner_member(
                    session,
                    created,
                    organization,
                    owner_email=owner_email,
                    owner_name=owner_name,
                    owner_external_id=owner_external_id,
                    send_webhook=False,
                )
        except IntegrityError as e:
            error_str = str(e)
            if "ix_customers_organization_id_email_not_null" in error_str:
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "value_error",
                            "loc": ("body", "email"),
                            "msg": "A customer with this email address already exists.",
                            "input": customer.email,
                        }
                    ]
                ) from e
            if "customers_organization_id_external_id_key" in error_str:
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "value_error",
                            "loc": ("body", "external_id"),
                            "msg": "A customer with this external ID already exists.",
                            "input": customer.external_id,
                        }
                    ]
                ) from e
            raise

        # `create_owner_member` fills `created.owner` in-memory when it resolves a
        # member; if none was created, mark the relationship as loaded-and-empty
        # here.
        # Without this, response serialization would emit IO mid-render
        if created.email is None and owner is None:
            created.owner = None
        return created

    async def update(
        self,
        session: AsyncSession,
        customer: Customer,
        customer_update: CustomerUpdate | CustomerUpdateExternalID,
    ) -> Customer:
        repository = CustomerRepository.from_session(session)

        email_changed = False

        errors: list[ValidationError] = []
        if customer_update.email is not MISSING and (
            customer.email is None
            or customer.email.lower() != customer_update.email.lower()
        ):
            already_exists = await repository.get_by_email_and_organization(
                customer_update.email, customer.organization_id
            )
            if already_exists:
                errors.append(
                    {
                        "type": "value_error",
                        "loc": ("body", "email"),
                        "msg": "A customer with this email address already exists.",
                        "input": customer_update.email,
                    }
                )

            customer.email = customer_update.email
            customer.email_verified = False
            email_changed = True

        # Validate external_id changes (only for CustomerUpdate schema)
        if (
            isinstance(customer_update, CustomerUpdate)
            and customer_update.external_id is not MISSING
            and customer.external_id != customer_update.external_id
        ):
            if customer.external_id is not None:
                # external_id was already set - cannot be changed
                errors.append(
                    {
                        "type": "value_error",
                        "loc": ("body", "external_id"),
                        "msg": "Customer external ID cannot be updated.",
                        "input": customer_update.external_id,
                    }
                )
            elif await repository.get_by_external_id_and_organization(
                customer_update.external_id, customer.organization_id
            ):
                # Setting new external_id that already exists
                errors.append(
                    {
                        "type": "value_error",
                        "loc": ("body", "external_id"),
                        "msg": "A customer with this external ID already exists.",
                        "input": customer_update.external_id,
                    }
                )

        # Prevent downgrade from team to individual
        if (
            isinstance(customer_update, CustomerUpdate)
            and customer_update.type is not MISSING
            and customer.type == CustomerType.team
            and customer_update.type != CustomerType.team
        ):
            errors.append(
                {
                    "type": "value_error",
                    "loc": ("body", "type"),
                    "msg": "Customer type cannot be downgraded from 'team' to 'individual'.",
                    "input": customer_update.type,
                }
            )

        if errors:
            raise PolarRequestValidationError(errors)

        if customer_update.tax_id is not MISSING:
            if customer_update.tax_id is None:
                # Explicitly clearing the tax ID.
                customer.tax_id = None
            else:
                # A new tax ID value was provided; validate it against the
                # (possibly updated) billing address country.
                billing_address = self._get_billing_address_for_tax_id_validation(
                    customer, customer_update
                )
                if billing_address is None:
                    raise PolarRequestValidationError(
                        [
                            {
                                "type": "missing",
                                "loc": ("body", "billing_address"),
                                "msg": "Country is required to validate tax ID.",
                                "input": None,
                            }
                        ]
                    )
                try:
                    customer.tax_id = validate_tax_id(
                        customer_update.tax_id, billing_address.country
                    )
                except InvalidTaxID as e:
                    raise PolarRequestValidationError(
                        [
                            {
                                "type": "invalid",
                                "loc": ("body", "tax_id"),
                                "msg": "Invalid tax ID.",
                                "input": customer_update.tax_id,
                            }
                        ]
                    ) from e
        elif (
            customer_update.billing_address is not MISSING
            and customer.tax_id is not None
        ):
            # Billing address changed while an existing tax ID is set:
            # re-validate the existing tax ID against the new country.
            billing_address = self._get_billing_address_for_tax_id_validation(
                customer, customer_update
            )
            if billing_address is None:
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "missing",
                            "loc": ("body", "billing_address"),
                            "msg": "Country is required to validate tax ID.",
                            "input": None,
                        }
                    ]
                )
            try:
                customer.tax_id = validate_tax_id(
                    customer.tax_id[0], billing_address.country
                )
            except InvalidTaxID as e:
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "invalid",
                            "loc": ("body", "tax_id"),
                            "msg": "Invalid tax ID.",
                            "input": customer.tax_id[0],
                        }
                    ]
                ) from e

        if customer_update.billing_address is not MISSING:
            customer.billing_address = customer_update.billing_address

        try:
            updated_customer = await repository.update(
                customer,
                update_dict=customer_update.model_dump(
                    exclude={"email", "tax_id", "billing_address"},
                    exclude_unset=True,
                    by_alias=True,
                ),
            )
        except IntegrityError as e:
            error_str = str(e)
            if "customers_organization_id_external_id_key" in error_str:
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "value_error",
                            "loc": ("body", "external_id"),
                            "msg": "A customer with this external ID already exists.",
                            "input": customer_update.external_id
                            if isinstance(customer_update, CustomerUpdate)
                            and customer_update.external_id is not MISSING
                            else None,
                        }
                    ]
                ) from e
            raise

        if email_changed or "name" in customer_update.model_fields_set:
            await member_service.sync_owner(session, updated_customer)

        return updated_customer

    async def upgrade_to_team(
        self, session: AsyncSession, customer: Customer
    ) -> Customer:
        """Upgrade a customer to the 'team' type for seat-based purchases.

        One-way and idempotent: customers already on 'team' (or any non-individual
        type) are left untouched.
        """
        if customer.type != CustomerType.individual:
            return customer

        repository = CustomerRepository.from_session(session)
        return await repository.update(
            customer,
            update_dict={"type": CustomerType.team},
            flush=True,
        )

    async def delete(
        self,
        session: AsyncSession,
        customer: Customer,
        *,
        anonymize: bool = False,
    ) -> Customer:
        enqueue_job("subscription.cancel_customer", customer_id=customer.id)
        enqueue_job("benefit.revoke_customer", customer_id=customer.id)

        repository = CustomerRepository.from_session(session)
        customer = await repository.soft_delete(customer)

        if anonymize:
            # Scrub PII from the deleted customer
            customer = await self.anonymize(session, customer)

        await member_service.delete_by_customer(session, customer.id)

        return customer

    async def get_restorable_owner(
        self, session: AsyncReadSession, customer: Customer
    ) -> Member | None:
        owner = await MemberRepository.from_session(session).get_owner_by_customer_id(
            customer.id, include_deleted=True
        )
        if owner is not None and self.can_restore_owner(customer, owner):
            return owner
        return None

    def can_restore_owner(self, customer: Customer, owner: Member) -> bool:
        return (
            owner.is_deleted
            and owner.role == MemberRole.owner
            and owner.customer_id == customer.id
            and owner.organization_id == customer.organization_id
            and not self._is_anonymized(customer)
            and (
                customer.type == CustomerType.team
                or (
                    customer.email is not None
                    and owner.email.lower() == customer.email.lower()
                )
            )
        )

    async def restore_owner(
        self, session: AsyncSession, customer: Customer, owner: Member
    ) -> None:
        sessions = MemberSessionRepository.from_session(session)
        await sessions.revoke_by_member_id(owner.id)
        members = MemberRepository.from_session(session)
        customer.owner = await members.update(owner, update_dict={"deleted_at": None})

    async def restore(self, session: AsyncSession, customer: Customer) -> Customer:
        owner = await self.get_restorable_owner(session, customer)
        if owner is not None:
            await self.restore_owner(session, customer, owner)
        repository = CustomerRepository.from_session(session)
        return await repository.update(customer, update_dict={"deleted_at": None})

    async def anonymize(
        self,
        session: AsyncSession,
        customer: Customer,
    ) -> Customer:
        """
        Anonymize customer PII for GDPR compliance.

        This anonymizes personal data while:
        - Preserving the Stripe customer ID for payment history
        - Preserving external_id and tax_id for legal/tax reasons
        - Preserving name for businesses (identified by having tax_id)
        - Anonymizing every member, including soft-deleted ones
        - Keeping order and subscription records intact (invoices are immutable)

        This only scrubs PII; it does not delete the customer. Callers wanting
        both use `delete(..., anonymize=True)`, which anonymizes and then
        soft-deletes.

        This is idempotent - calling it on an already-anonymized customer
        will return success without making changes.
        """
        if self._is_anonymized(customer):
            return customer

        repository = CustomerRepository.from_session(session)
        update_dict: dict[str, Any] = {}

        # Anonymize email (if present)
        if customer.email is not None:
            update_dict["email"] = anonymize_email_for_deletion(
                customer.email, customer.created_at
            )
        update_dict["email_verified"] = False

        # Anonymize name only for individuals (no tax_id = individual)
        # Businesses (has tax_id) retain name for legal reasons
        if customer.tax_id is None and customer.name:
            update_dict["name"] = anonymize_for_deletion(
                customer.name, customer.created_at
            )

        # Anonymize billing_name (always, if present)
        if customer._billing_name:
            update_dict["_billing_name"] = anonymize_for_deletion(
                customer._billing_name, customer.created_at
            )

        # Clear address (invoices retain original)
        update_dict["billing_address"] = None

        # Clear OAuth tokens
        update_dict["_oauth_accounts"] = {}

        # Record anonymization timestamp in metadata
        user_metadata = dict(customer.user_metadata) if customer.user_metadata else {}
        user_metadata["__anonymized_at"] = utc_now().isoformat()
        update_dict["user_metadata"] = user_metadata

        # NOTE: external_id and tax_id are RETAINED for legal reasons

        # The repository.update() method automatically enqueues the webhook job
        customer = await repository.update(customer, update_dict=update_dict)

        member_repository = MemberRepository.from_session(session)
        for member in await member_repository.list_by_customer(
            customer.id, include_deleted=True
        ):
            await member_repository.anonymize(member)

        return customer

    def _get_billing_address_for_tax_id_validation(
        self,
        customer: Customer,
        customer_update: CustomerUpdate | CustomerUpdateExternalID,
    ) -> Address | None:
        # Resolve the billing address used for tax ID validation: prefer the
        # value from this update payload (if explicitly provided and non-null),
        # otherwise fall back to the customer's existing billing address.
        if customer_update.billing_address is not MISSING:
            return customer_update.billing_address
        return customer.billing_address

    def _is_anonymized(self, customer: Customer) -> bool:
        if customer.user_metadata.get("__anonymized_at") is not None:
            return True
        # Backward compat: customers anonymized before __anonymized_at was added
        return bool(
            customer.email is not None
            and customer.email.endswith(f"@{ANONYMIZED_EMAIL_DOMAIN}")
        )

    async def get_email_recipients(
        self,
        session: AsyncReadSession,
        customer: Customer,
    ) -> Sequence[str]:
        """Return deduplicated email addresses to use for notifications.

        For team customers: customer.email (if any) + owner/billing_manager emails.
        For individual customers: customer.email.

        In Sandbox, keep only recipients whose mailbox matches that of a
        member of the customer's organization.
        """
        emails: list[str] = []

        if customer.email is not None:
            emails.append(customer.email)

        is_team = customer.type == CustomerType.team
        if is_team:
            member_repository = MemberRepository.from_session(session)
            members = await member_repository.list_by_customer(customer.id)
            for m in members:
                if (
                    m.email is not None
                    and m.role in (MemberRole.owner, MemberRole.billing_manager)
                    and m.email not in emails
                ):
                    emails.append(m.email)

        if settings.is_sandbox():
            return await self._filter_sandbox_recipients(session, customer, emails)

        return emails

    async def _filter_sandbox_recipients(
        self,
        session: AsyncReadSession,
        customer: Customer,
        emails: Sequence[str],
    ) -> Sequence[str]:
        """Restrict recipients to organization members in Sandbox.

        In Sandbox we never want a customer-facing email to leave the platform
        unless it lands in the inbox of someone working on the organization.
        Normalize both addresses for comparison and keep the original recipient
        address for delivery.
        """
        user_orgs = await user_organization_service.list_by_org(
            session, customer.organization_id
        )
        allowed: set[str] = set()
        for user_org in user_orgs:
            try:
                allowed.add(normalize_email(user_org.user.email))
            except EmailNotValidError:
                continue

        filtered: list[str] = []
        for email in emails:
            try:
                normalized = normalize_email(email)
            except EmailNotValidError:
                continue
            if normalized in allowed:
                filtered.append(email)

        if len(filtered) < len(emails):
            log.info(
                "customer.sandbox_recipients_filtered",
                customer_id=str(customer.id),
                organization_id=str(customer.organization_id),
                blocked_count=len(emails) - len(filtered),
            )

        return filtered

    async def create_portal_url_for_recipient(
        self,
        session: AsyncSession,
        customer: Customer,
        recipient_email: str,
        *,
        organization: Organization,
        path: str = "",
        resource_id: uuid.UUID | None = None,
    ) -> str:
        portal_url = f"{organization.hosted_portal_url}{path}"
        if (
            customer.type == CustomerType.individual
            and customer.email == recipient_email
        ):
            token, _ = await customer_session_service.create_customer_session(
                session, customer
            )
        else:
            member_repository = MemberRepository.from_session(session)
            member = await member_repository.get_by_customer_and_email(
                customer, recipient_email
            )
            if member is None:
                return portal_url
            token, _ = await member_session_service.create_member_session(
                session, member
            )

        params = {"customer_session_token": token, "email": recipient_email}
        if resource_id is not None:
            params["id"] = str(resource_id)
        return f"{portal_url}?{urlencode(params)}"

    async def list_payment_methods(
        self,
        session: AsyncReadSession,
        customer: Customer,
        *,
        pagination: PaginationParams,
    ) -> tuple[Sequence[PaymentMethod], int]:
        repository = PaymentMethodRepository.from_session(session)
        statement = repository.get_by_customer_statement(customer.id).order_by(
            PaymentMethod.created_at.desc()
        )
        return await repository.paginate(
            statement, limit=pagination.limit, page=pagination.page
        )

    async def get_export(
        self,
        session: AsyncReadSession,
        customer: Customer,
    ) -> dict[str, Any]:
        payment_method_repository = PaymentMethodRepository.from_session(session)
        payment_methods = await payment_method_repository.list_by_customer(customer.id)

        subscription_repository = SubscriptionRepository.from_session(session)
        subscriptions = await subscription_repository.get_all_by_customer(
            customer.id,
            options=(joinedload(Subscription.product),),
        )

        order_repository = OrderRepository.from_session(session)
        orders = await order_repository.get_all_by_customer(
            customer.id,
            options=(joinedload(Order.product),),
        )

        benefit_grant_repository = BenefitGrantRepository.from_session(session)
        benefit_grants = await benefit_grant_repository.get_all_by_customer(
            customer.id,
            options=(joinedload(BenefitGrant.benefit),),
        )

        return {
            "customer": {
                "id": str(customer.id),
                "email": customer.email,
                "name": customer.name,
                "billing_name": customer.billing_name,
                "billing_address": customer.billing_address.model_dump()
                if customer.billing_address
                else None,
                "tax_id": list(customer.tax_id) if customer.tax_id else None,
                "external_id": customer.external_id,
                "created_at": customer.created_at.isoformat(),
                "modified_at": customer.modified_at.isoformat()
                if customer.modified_at
                else None,
            },
            "subscriptions": [
                {
                    "id": str(sub.id),
                    "status": sub.status,
                    "product_id": str(sub.product_id),
                    "product_name": sub.product.name,
                    "amount": sub.amount,
                    "currency": sub.currency,
                    "recurring_interval": sub.recurring_interval,
                    "started_at": sub.started_at.isoformat()
                    if sub.started_at
                    else None,
                    "ended_at": sub.ended_at.isoformat() if sub.ended_at else None,
                    "current_period_start": sub.current_period_start.isoformat(),
                    "current_period_end": sub.current_period_end.isoformat(),
                    "cancel_at_period_end": sub.cancel_at_period_end,
                    "canceled_at": sub.canceled_at.isoformat()
                    if sub.canceled_at
                    else None,
                    "created_at": sub.created_at.isoformat(),
                    "modified_at": sub.modified_at.isoformat()
                    if sub.modified_at
                    else None,
                }
                for sub in subscriptions
            ],
            "orders": [
                {
                    "id": str(order.id),
                    "status": order.status,
                    "invoice_number": order.invoice_number,
                    "product_id": str(order.product_id),
                    "product_name": order.product.name if order.product else None,
                    "subtotal_amount": order.subtotal_amount,
                    "discount_amount": order.discount_amount,
                    "net_amount": order.net_amount,
                    "tax_amount": order.tax_amount,
                    "total_amount": order.total_amount,
                    "currency": order.currency,
                    "billing_reason": order.billing_reason,
                    "created_at": order.created_at.isoformat(),
                    "modified_at": order.modified_at.isoformat()
                    if order.modified_at
                    else None,
                }
                for order in orders
            ],
            "payment_methods": [
                {
                    "id": str(pm.id),
                    "type": pm.type,
                    "method_metadata": pm.method_metadata,
                    "created_at": pm.created_at.isoformat(),
                    "modified_at": pm.modified_at.isoformat()
                    if pm.modified_at
                    else None,
                }
                for pm in payment_methods
            ],
            "benefit_grants": [
                {
                    "id": str(grant.id),
                    "benefit_id": str(grant.benefit_id),
                    "benefit_type": grant.benefit.type,
                    "benefit_description": grant.benefit.description,
                    "is_granted": grant.is_granted,
                    "is_revoked": grant.is_revoked,
                    "granted_at": grant.granted_at.isoformat()
                    if grant.granted_at
                    else None,
                    "revoked_at": grant.revoked_at.isoformat()
                    if grant.revoked_at
                    else None,
                    "subscription_id": str(grant.subscription_id)
                    if grant.subscription_id
                    else None,
                    "order_id": str(grant.order_id) if grant.order_id else None,
                    "created_at": grant.created_at.isoformat(),
                }
                for grant in benefit_grants
            ],
        }

    async def get_state(
        self,
        session: AsyncReadSession,
        redis: Redis,
        customer: Customer,
        cache: bool = True,
    ) -> CustomerState:
        # 👋 Whenever you change the state schema,
        # please also update the cache key with a version number.
        cache_key = f"polar:customer_state:v11:{customer.id}"

        if cache:
            raw_state = await redis.get(cache_key)
            if raw_state is not None:
                state = _CustomerStateAdapter.validate_json(raw_state)
                await self._apply_reducer_units(session, redis, customer, state)
                return state

        subscription_repository = SubscriptionRepository.from_session(session)
        customer.active_subscriptions = (
            await subscription_repository.list_active_by_customer(
                customer.id, options=(joinedload(Subscription.product),)
            )
        )

        benefit_grant_repository = BenefitGrantRepository.from_session(session)
        customer.granted_benefits = (
            await benefit_grant_repository.list_granted_and_unsuppressed_by_customers(
                [customer.id],
                options=(
                    joinedload(BenefitGrant.benefit),
                    joinedload(BenefitGrant.member),
                ),
            )
        )

        customer_meter_repository = CustomerMeterRepository.from_session(session)
        customer.active_meters = await customer_meter_repository.get_all_by_customer(
            customer.id,
            options=(joinedload(CustomerMeter.meter),),
        )

        state = _CustomerStateAdapter.validate_python(customer, from_attributes=True)

        # Cached with zeroed units: live reducer units are applied on every read.
        # Every API version reads this cache, so it keeps the fields of all of them.
        with all_api_versions():
            cached_state = state.model_dump_json()
        await redis.set(
            cache_key,
            cached_state,
            ex=int(timedelta(hours=1).total_seconds()),
        )
        await self._apply_reducer_units(session, redis, customer, state)

        return state

    async def _apply_reducer_units(
        self,
        session: AsyncReadSession,
        redis: Redis,
        customer: Customer,
        state: CustomerState,
    ) -> None:
        if not state.active_meters:
            return
        pairs = [(customer, meter.meter_id) for meter in state.active_meters]
        units = await reducer_service.get_customer_meter_units(session, redis, pairs)
        for meter, (consumed, credited) in zip(state.active_meters, units, strict=True):
            consumed_units = Decimal(0) if consumed is None else consumed
            credited_units = Decimal(0) if credited is None else credited
            meter.consumed_units = float(consumed_units)
            meter.credited_units = float(credited_units)
            meter.balance = float(credited_units - consumed_units)

    async def state_changed(
        self, session: AsyncSession, redis: Redis, customer: Customer
    ) -> None:
        await self.get_state(session, redis, customer, cache=False)
        enqueue_job(
            "customer.webhook", WebhookEventType.customer_state_changed, customer.id
        )

    async def webhook(
        self,
        session: AsyncSession,
        redis: Redis,
        event_type: CustomerWebhookEventType,
        customer: Customer,
    ) -> None:
        if event_type == WebhookEventType.customer_state_changed:
            timestamp = await webhook_service.get_database_clock(session)
            data = await self.get_state(session, redis, customer, cache=False)
            await webhook_service.send(
                session,
                customer.organization,
                WebhookEventType.customer_state_changed,
                data,
                timestamp=timestamp,
            )
        else:
            await webhook_service.send(
                session, customer.organization, event_type, customer
            )

        # For created, updated and deleted events, also trigger a state changed event
        if event_type in (
            WebhookEventType.customer_created,
            WebhookEventType.customer_updated,
            WebhookEventType.customer_deleted,
        ):
            await self.webhook(
                session, redis, WebhookEventType.customer_state_changed, customer
            )


customer = CustomerService()
