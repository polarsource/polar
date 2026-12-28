from typing import Annotated

from fastapi import Depends

from polar.auth.dependencies import Authenticator
from polar.auth.models import AuthSubject, Organization, Platform, User
from polar.auth.permission import OrganizationPermission
from polar.auth.scope import Scope
from polar.authz.service import assert_organization_permission
from polar.config import settings
from polar.exceptions import NotPermitted, ResourceNotFound
from polar.models import OAuth2Token
from polar.oauth2.constants import CLI_CLIENT_IDS
from polar.organization.schemas import OrganizationID
from polar.organization.service import organization as organization_service
from polar.postgres import AsyncSession, get_db_session

_CLIRead = Authenticator(
    required_scopes={
        Scope.webhooks_read,
        Scope.webhooks_write,
    },
    allowed_subjects={Platform, User, Organization},
)
CLIRead = Annotated[AuthSubject[Platform | User | Organization], Depends(_CLIRead)]


async def get_cli_webhook_organization(
    id: OrganizationID,
    auth_subject: CLIRead,
    session: AsyncSession = Depends(get_db_session),
) -> Organization:
    organization = await organization_service.get(session, auth_subject, id)
    if organization is None:
        raise ResourceNotFound()

    await assert_organization_permission(
        session,
        auth_subject,
        organization.id,
        OrganizationPermission.organization_manage,
    )
    return organization


CLIWebhookOrganization = Annotated[Organization, Depends(get_cli_webhook_organization)]


_CLIIdentity = Authenticator(
    allowed_subjects={User}, required_scopes={Scope.identity_tokens_write}
)


async def get_cli_user(
    auth_subject: Annotated[AuthSubject[User], Depends(_CLIIdentity)],
) -> User:
    token = auth_subject.session
    client_id = CLI_CLIENT_IDS.get(settings.BASE_URL)
    if not isinstance(token, OAuth2Token) or token.client_id != client_id:
        raise NotPermitted()
    return auth_subject.subject


CLIUser = Annotated[User, Depends(get_cli_user)]
