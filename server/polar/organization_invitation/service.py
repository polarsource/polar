from collections.abc import Sequence
from datetime import timedelta
from uuid import UUID

from sqlalchemy.exc import IntegrityError

from polar.config import settings
from polar.email.schemas import OrganizationInviteEmail, OrganizationInviteProps
from polar.email.sender import enqueue_email_template
from polar.exceptions import PolarError
from polar.kit.crypto import generate_token_hash_pair
from polar.kit.utils import utc_now
from polar.models import Organization, OrganizationInvitation, User
from polar.models.organization import OrganizationStatus
from polar.models.user_organization import OrganizationRole
from polar.organization.service import organization as organization_service
from polar.postgres import AsyncReadSession, AsyncSession
from polar.user.repository import UserRepository
from polar.user_organization.service import (
    user_organization as user_organization_service,
)

from .repository import OrganizationInvitationRepository

INVITATION_TOKEN_PREFIX = "polar_oi_"
INVITATION_TTL = timedelta(days=7)
INVITATION_LIMIT = 25
CREATED_ORGANIZATION_INVITATION_LIMIT = 2
INVITATION_LIMIT_PERIOD = timedelta(days=1)


class InvitationNotFound(PolarError):
    def __init__(self) -> None:
        super().__init__("Invitation not found or expired.", 404)


class AlreadyMember(PolarError):
    def __init__(self) -> None:
        super().__init__("This user is already a member of the organization.", 409)


class InvitationLimitReached(PolarError):
    def __init__(self) -> None:
        super().__init__(
            "This organization has sent too many invitations. Try again later.", 429
        )


class OrganizationInvitationService:
    async def invite(
        self,
        session: AsyncSession,
        organization: Organization,
        email: str,
        role: OrganizationRole,
        inviter: User,
    ) -> OrganizationInvitation:
        email = email.lower()
        user = await UserRepository.from_session(session).get_by_email(email)
        if user is not None and (
            await user_organization_service.get_by_user_and_org(
                session, user.id, organization.id
            )
        ):
            raise AlreadyMember()

        repository = OrganizationInvitationRepository.from_session(session)
        await repository.lock(organization.id)
        recent_count = await repository.count_created_since(
            organization.id, utc_now() - INVITATION_LIMIT_PERIOD
        )
        limit = (
            CREATED_ORGANIZATION_INVITATION_LIMIT
            if organization.status == OrganizationStatus.CREATED
            else INVITATION_LIMIT
        )
        if recent_count >= limit:
            raise InvitationLimitReached()

        token, token_hash = generate_token_hash_pair(prefix=INVITATION_TOKEN_PREFIX)
        expires_at = utc_now() + INVITATION_TTL
        invitation = await repository.get_pending_by_email(organization.id, email)
        if invitation is None:
            try:
                async with session.begin_nested():
                    invitation = await repository.create(
                        OrganizationInvitation(
                            organization=organization,
                            email=email,
                            role=role,
                            inviter=inviter,
                            token_hash=token_hash,
                            expires_at=expires_at,
                        ),
                        flush=True,
                    )
            except IntegrityError:
                invitation = await repository.get_pending_by_email(
                    organization.id, email
                )
                if invitation is None:
                    raise
        if invitation.token_hash != token_hash:
            invitation = await repository.update(
                invitation,
                update_dict={
                    "role": role,
                    "inviter": inviter,
                    "token_hash": token_hash,
                    "expires_at": expires_at,
                },
            )

        enqueue_email_template(
            OrganizationInviteEmail(
                props=OrganizationInviteProps(
                    email=email,
                    organization_id=organization.id,
                    organization_name=organization.display_name,
                    inviter_email=inviter.email,
                    role=role,
                    invite_url=settings.generate_frontend_url(f"/invitations/{token}"),
                )
            ),
            to_email_addr=email,
            subject=f"You've been invited to {organization.display_name} on Polar",
        )
        return invitation

    async def get_pending(
        self, session: AsyncReadSession, token: str
    ) -> OrganizationInvitation:
        repository = OrganizationInvitationRepository.from_session(session)
        invitation = await repository.get_pending_by_token(token)
        if invitation is None:
            raise InvitationNotFound()
        return invitation

    async def accept(
        self, session: AsyncSession, token: str, user: User
    ) -> OrganizationInvitation:
        invitation = await self.get_pending(session, token)
        if invitation.email != user.email.lower():
            raise InvitationNotFound()
        if (
            await user_organization_service.get_by_user_and_org(
                session, user.id, invitation.organization_id
            )
            is None
        ):
            await organization_service.add_user(
                session, invitation.organization, user, role=invitation.role
            )
        repository = OrganizationInvitationRepository.from_session(session)
        return await repository.update(
            invitation, update_dict={"accepted_at": utc_now()}
        )

    async def list_pending(
        self, session: AsyncReadSession, organization: Organization
    ) -> Sequence[OrganizationInvitation]:
        repository = OrganizationInvitationRepository.from_session(session)
        return await repository.list_pending_by_organization(organization.id)

    async def revoke(
        self, session: AsyncSession, organization: Organization, id: UUID
    ) -> None:
        repository = OrganizationInvitationRepository.from_session(session)
        invitation = await repository.get_pending_by_id(organization.id, id)
        if invitation is None:
            raise InvitationNotFound()
        await repository.soft_delete(invitation)


organization_invitation = OrganizationInvitationService()
