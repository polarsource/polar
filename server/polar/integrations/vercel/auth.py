from typing import Annotated

from fastapi import Depends

from polar.auth.dependencies import Authenticator
from polar.auth.models import AuthSubject, Organization, User
from polar.auth.scope import Scope

_VercelDrainRead = Authenticator(
    required_scopes={Scope.organizations_read, Scope.organizations_write},
    allowed_subjects={User, Organization},
)
VercelDrainRead = Annotated[AuthSubject[User | Organization], Depends(_VercelDrainRead)]

_VercelDrainWrite = Authenticator(
    required_scopes={Scope.organizations_write},
    allowed_subjects={User, Organization},
)
VercelDrainWrite = Annotated[
    AuthSubject[User | Organization], Depends(_VercelDrainWrite)
]
