import uuid
from collections.abc import Sequence

import structlog

from polar.config import settings
from polar.customer.repository import CustomerRepository
from polar.email.schemas import CustomerSessionCodeEmail, CustomerSessionCodeProps
from polar.email.sender import enqueue_email_template
from polar.exceptions import PolarError
from polar.member.repository import MemberRepository
from polar.member.service import member_service
from polar.models import (
    Member,
    Organization,
)
from polar.postgres import AsyncSession

log = structlog.get_logger()


class CustomerSessionError(PolarError): ...


class OrganizationDoesNotExist(CustomerSessionError):
    def __init__(self, organization_id: uuid.UUID) -> None:
        self.organization_id = organization_id
        message = f"Organization {organization_id} does not exist."
        super().__init__(message)


class CustomerDoesNotExist(CustomerSessionError):
    def __init__(self, email: str, organization: Organization) -> None:
        self.email = email
        self.organization = organization
        message = f"Customer does not exist for email {email} and organization {organization.id}."
        super().__init__(message)


class CustomerSessionCodeInvalidOrExpired(CustomerSessionError):
    def __init__(self) -> None:
        super().__init__(
            "This customer session code is invalid or has expired.", status_code=401
        )


class CustomerSessionService:
    async def get_or_create_members(
        self,
        session: AsyncSession,
        email: str,
        organization: Organization,
    ) -> Sequence[Member]:
        """Resolve portal members, creating a missing owner only at login request."""
        member_repository = MemberRepository.from_session(session)
        members = await member_repository.list_by_email_and_organization(
            email, organization.id
        )

        if not members:
            # Try to find customer and auto-create owner member
            customer_repository = CustomerRepository.from_session(session)
            customer = await customer_repository.get_by_email_and_organization(
                email, organization.id
            )
            if customer is not None:
                member = await member_service.create_owner_member(
                    session, customer, organization
                )
                if member is not None:
                    member.customer = customer
                    members = [member]

        if not members:
            raise CustomerDoesNotExist(email, organization)

        return members

    async def get_member_for_selection(
        self,
        session: AsyncSession,
        email: str,
        organization_id: uuid.UUID,
        customer_id: uuid.UUID,
    ) -> Member:
        member_repository = MemberRepository.from_session(session)
        members = await member_repository.list_by_email_and_organization(
            email, organization_id
        )
        for member in members:
            if member.customer_id == customer_id:
                return member
        raise CustomerSessionCodeInvalidOrExpired()

    def send_code(
        self,
        organization: Organization,
        email: str,
        code: str,
        code_lifetime_minutes: int,
    ) -> None:
        domain = settings.frontend_hostname

        # Recipient is the login email (member.email in the member flow); the
        # customer record may have no email (team customer) or a billing one.
        enqueue_email_template(
            CustomerSessionCodeEmail(
                props=CustomerSessionCodeProps.model_validate(
                    {
                        "email": email,
                        "organization": organization,
                        "code": code,
                        "code_lifetime_minutes": code_lifetime_minutes,
                        "url": f"{organization.hosted_portal_url}/authenticate"
                        if organization.has_hosted_portal
                        else None,
                        "domain": domain,
                    }
                )
            ),
            **organization.email_from_reply,
            to_email_addr=email,
            subject=f"Access your {organization.display_name} purchases",
            unsuppress=True,
        )

        if settings.is_development():
            log.info(
                "\n"
                "╔══════════════════════════════════════════════════════════╗\n"
                "║                                                          ║\n"
                f"║           🔑 CUSTOMER SESSION CODE: {code}              ║\n"
                "║                                                          ║\n"
                "╚══════════════════════════════════════════════════════════╝"
            )


customer_session = CustomerSessionService()
