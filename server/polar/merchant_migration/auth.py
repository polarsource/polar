from typing import Annotated

from fastapi import Depends

from polar.auth.dependencies import Authenticator
from polar.auth.models import AuthSubject, Organization, Platform, User
from polar.auth.scope import Scope

_MerchantMigrationRead = Authenticator(
    required_scopes={Scope.organizations_read, Scope.organizations_write},
    allowed_subjects={Platform, User, Organization},
)
MerchantMigrationRead = Annotated[
    AuthSubject[Platform | User | Organization], Depends(_MerchantMigrationRead)
]

_MerchantMigrationWrite = Authenticator(
    required_scopes={Scope.organizations_write},
    allowed_subjects={Platform, User, Organization},
)
MerchantMigrationWrite = Annotated[
    AuthSubject[Platform | User | Organization], Depends(_MerchantMigrationWrite)
]
