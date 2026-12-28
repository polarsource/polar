from uuid import UUID

from fastapi import Depends, status

from polar.auth.dependencies import WebUserSession
from polar.authz.dependencies import AuthorizeMembersManage, AuthorizeMembersRead
from polar.kit.pagination import ListResource, Pagination
from polar.models import OrganizationInvitation
from polar.openapi import APITag
from polar.postgres import (
    AsyncReadSession,
    AsyncSession,
    get_db_read_session,
    get_db_session,
)
from polar.routing import APIRouter

from .schemas import OrganizationInvitation as OrganizationInvitationSchema
from .schemas import OrganizationInvitationAccept, OrganizationInvitationPreview
from .service import InvitationNotFound
from .service import organization_invitation as organization_invitation_service

router = APIRouter(
    prefix="/organization-invitations",
    tags=["organization_invitations", APITag.private],
)
organization_router = APIRouter(
    prefix="/organizations/{id}/invitations",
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


@organization_router.get("/", response_model=ListResource[OrganizationInvitationSchema])
async def list_pending(
    authz: AuthorizeMembersRead,
    session: AsyncReadSession = Depends(get_db_read_session),
) -> ListResource[OrganizationInvitationSchema]:
    """List pending invitations of an organization."""
    invitations = await organization_invitation_service.list_pending(
        session, authz.organization
    )
    return ListResource(
        items=[OrganizationInvitationSchema.model_validate(i) for i in invitations],
        pagination=Pagination(total_count=len(invitations), max_page=1),
    )


@organization_router.delete(
    "/{invitation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={404: {"model": InvitationNotFound.schema()}},
)
async def revoke(
    invitation_id: UUID,
    authz: AuthorizeMembersManage,
    session: AsyncSession = Depends(get_db_session),
) -> None:
    """Revoke a pending invitation."""
    await organization_invitation_service.revoke(
        session, authz.organization, invitation_id
    )
