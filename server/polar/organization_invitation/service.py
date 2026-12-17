from polar.exceptions import PolarError
from polar.kit.utils import utc_now
from polar.models import OrganizationInvitation, User
from polar.organization.service import organization as organization_service
from polar.postgres import AsyncReadSession, AsyncSession
from polar.user_organization.service import (
    user_organization as user_organization_service,
)

from .repository import OrganizationInvitationRepository


class InvitationNotFound(PolarError):
    def __init__(self) -> None:
        super().__init__("Invitation not found or expired.", 404)


class OrganizationInvitationService:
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


organization_invitation = OrganizationInvitationService()
