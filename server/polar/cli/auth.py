from typing import Annotated

from fastapi import Depends

from polar.auth.dependencies import Authenticator
from polar.auth.models import AuthSubject, Organization, Platform, User
from polar.auth.scope import Scope
from polar.config import settings
from polar.exceptions import NotPermitted
from polar.models import OAuth2Token
from polar.oauth2.constants import CLI_CLIENT_IDS

_CLIRead = Authenticator(
    required_scopes={
        Scope.webhooks_read,
        Scope.webhooks_write,
    },
    allowed_subjects={Platform, User, Organization},
)
CLIRead = Annotated[AuthSubject[Platform | User | Organization], Depends(_CLIRead)]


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
