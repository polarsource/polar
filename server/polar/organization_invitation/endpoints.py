from fastapi import Depends

from polar.auth.dependencies import WebUserSession
from polar.models import OrganizationInvitation
from polar.openapi import APITag
from polar.postgres import (
    AsyncReadSession,
    AsyncSession,
    get_db_read_session,
    get_db_session,
)
from polar.routing import APIRouter

from .schemas import OrganizationInvitationAccept, OrganizationInvitationPreview
from .service import InvitationNotFound
from .service import organization_invitation as organization_invitation_service

router = APIRouter(
    prefix="/organization-invitations",
    tags=["organization_invitations", APITag.private],
)


@router.get(
    "/{token}",
    response_model=OrganizationInvitationPreview,
    responses={404: {"model": InvitationNotFound.schema()}},
)
async def get(
    token: str,
    session: AsyncReadSession = Depends(get_db_read_session),
) -> OrganizationInvitation:
    """Get a pending invitation from its token."""
    return await organization_invitation_service.get_pending(session, token)


@router.post(
    "/accept",
    response_model=OrganizationInvitationPreview,
    responses={404: {"model": InvitationNotFound.schema()}},
)
async def accept(
    invitation_accept: OrganizationInvitationAccept,
    auth_subject: WebUserSession,
    session: AsyncSession = Depends(get_db_session),
) -> OrganizationInvitation:
    """Accept an invitation and join its organization."""
    return await organization_invitation_service.accept(
        session, invitation_accept.token, auth_subject.subject
    )
