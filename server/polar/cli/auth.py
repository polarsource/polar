from typing import Annotated

from fastapi import Depends

from polar.auth.dependencies import Authenticator
from polar.auth.models import Agent, AuthSubject, Organization, User
from polar.auth.scope import Scope

WEBHOOK_SCOPES = {Scope.webhooks_read, Scope.webhooks_write}

_CLIRead = Authenticator(
    required_scopes=WEBHOOK_SCOPES,
    allowed_subjects={User, Organization},
)
CLIRead = Annotated[AuthSubject[User | Organization], Depends(_CLIRead)]

_CLITrigger = Authenticator(
    required_scopes={*WEBHOOK_SCOPES, Scope.organizations_read},
    allowed_subjects={User, Organization, Agent},
)
CLITrigger = Annotated[AuthSubject[User | Organization | Agent], Depends(_CLITrigger)]
