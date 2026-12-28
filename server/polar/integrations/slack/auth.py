from typing import Annotated

from fastapi import Depends

from polar.auth.dependencies import Authenticator
from polar.auth.models import AuthSubject, Organization, Platform, User
from polar.auth.scope import Scope

_SlackIntegrationRead = Authenticator(
    required_scopes={Scope.organizations_read, Scope.organizations_write},
    allowed_subjects={Platform, User, Organization},
)
SlackIntegrationRead = Annotated[
    AuthSubject[Platform | User | Organization], Depends(_SlackIntegrationRead)
]

_SlackIntegrationWrite = Authenticator(
    required_scopes={Scope.organizations_write},
    allowed_subjects={Platform, User, Organization},
)
SlackIntegrationWrite = Annotated[
    AuthSubject[Platform | User | Organization], Depends(_SlackIntegrationWrite)
]
