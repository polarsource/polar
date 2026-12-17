from typing import Annotated

from fastapi import Depends

from polar.auth.dependencies import Authenticator
from polar.auth.models import Agent, AuthSubject, Organization, Platform, User
from polar.auth.scope import Scope

_CatalogRead = Authenticator(
    required_scopes={Scope.catalogs_read, Scope.catalogs_write},
    allowed_subjects={Platform, User, Organization, Agent},
)
CatalogRead = Annotated[
    AuthSubject[Platform | User | Organization | Agent], Depends(_CatalogRead)
]

_CatalogWrite = Authenticator(
    required_scopes={Scope.products_write},
    allowed_subjects={Platform, User, Organization, Agent},
)
CatalogWrite = Annotated[
    AuthSubject[Platform | User | Organization | Agent], Depends(_CatalogWrite)
]

_CatalogMigrationWrite = Authenticator(
    required_scopes={Scope.subscriptions_write},
    allowed_subjects={Platform, User, Organization, Agent},
)
CatalogMigrationWrite = Annotated[
    AuthSubject[Platform | User | Organization | Agent], Depends(_CatalogMigrationWrite)
]

_CatalogOrganizationWrite = Authenticator(
    required_scopes={Scope.organizations_write},
    allowed_subjects={Platform, User, Organization, Agent},
)
CatalogOrganizationWrite = Annotated[
    AuthSubject[Platform | User | Organization | Agent],
    Depends(_CatalogOrganizationWrite),
]
