from typing import Annotated

from fastapi import Depends

from polar.auth.dependencies import Authenticator
from polar.auth.models import Agent, AuthSubject, User
from polar.auth.scope import Scope
from polar.models import Platform
from polar.models.organization import Organization

SECTION_SCOPES = {
    "settings": (Scope.organizations_read, Scope.organizations_write),
    "meters": (Scope.meters_read, Scope.meters_write),
    "custom_fields": (Scope.custom_fields_read, Scope.custom_fields_write),
    "benefits": (Scope.benefits_read, Scope.benefits_write),
    "products": (Scope.products_read, Scope.products_write),
}

_ConfigRead = Authenticator(
    required_scopes={scope for scopes in SECTION_SCOPES.values() for scope in scopes},
    allowed_subjects={Platform, User, Organization, Agent},
)
ConfigRead = Annotated[
    AuthSubject[Platform | User | Organization | Agent], Depends(_ConfigRead)
]

_ConfigWrite = Authenticator(
    required_scopes={write_scope for _, write_scope in SECTION_SCOPES.values()},
    allowed_subjects={Platform, User, Organization, Agent},
)
ConfigWrite = Annotated[
    AuthSubject[Platform | User | Organization | Agent], Depends(_ConfigWrite)
]

_ConfigOrganizationWrite = Authenticator(
    required_scopes={Scope.organizations_write},
    allowed_subjects={Platform, User, Organization, Agent},
)
ConfigOrganizationWrite = Annotated[
    AuthSubject[Platform | User | Organization | Agent],
    Depends(_ConfigOrganizationWrite),
]
