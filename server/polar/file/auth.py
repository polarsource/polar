from typing import Annotated

from fastapi.params import Depends

from polar.auth.dependencies import Authenticator
from polar.auth.models import Agent, AuthSubject, Organization, Platform, User
from polar.auth.scope import Scope

_FileRead = Authenticator(
    required_scopes={
        Scope.files_write,
        Scope.files_read,
    },
    allowed_subjects={Platform, User, Organization, Agent},
)
FileRead = Annotated[
    AuthSubject[Platform | User | Organization | Agent], Depends(_FileRead)
]

_FileWrite = Authenticator(
    required_scopes={
        Scope.files_write,
    },
    allowed_subjects={Platform, User, Organization, Agent},
)
FileWrite = Annotated[
    AuthSubject[Platform | User | Organization | Agent], Depends(_FileWrite)
]
