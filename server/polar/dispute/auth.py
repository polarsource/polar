from typing import Annotated

from fastapi import Depends

from polar.auth.dependencies import Authenticator
from polar.auth.models import AuthSubject, Organization, Platform, User
from polar.auth.scope import Scope

_DisputesRead = Authenticator(
    required_scopes={Scope.disputes_read, Scope.disputes_write},
    allowed_subjects={Platform, User, Organization},
)
DisputesRead = Annotated[
    AuthSubject[Platform | User | Organization], Depends(_DisputesRead)
]

_DisputesWrite = Authenticator(
    required_scopes={Scope.disputes_write},
    allowed_subjects={Platform, User, Organization},
)
DisputesWrite = Annotated[
    AuthSubject[Platform | User | Organization], Depends(_DisputesWrite)
]
