from typing import Annotated

from fastapi import Depends

from polar.auth.dependencies import Authenticator
from polar.auth.models import Agent, AuthSubject, User
from polar.auth.scope import Scope
from polar.models import Platform
from polar.models.organization import Organization

_CustomFieldRead = Authenticator(
    required_scopes={
        Scope.custom_fields_read,
        Scope.custom_fields_write,
    },
    allowed_subjects={Platform, User, Organization, Agent},
)
CustomFieldRead = Annotated[
    AuthSubject[Platform | User | Organization | Agent], Depends(_CustomFieldRead)
]

_CustomFieldWrite = Authenticator(
    required_scopes={
        Scope.custom_fields_write,
    },
    allowed_subjects={Platform, User, Organization, Agent},
)
CustomFieldWrite = Annotated[
    AuthSubject[Platform | User | Organization | Agent], Depends(_CustomFieldWrite)
]
